param([ValidateSet('Run','Smoke')][string]$Mode = 'Run')
$ErrorActionPreference = 'Stop'
try {
    Add-Type -AssemblyName System.Speech
    $SpeechAssembly = [System.Speech.Recognition.SpeechRecognitionEngine].Assembly.Location
} catch {
    if ($Mode -eq 'Smoke') { Write-Output 'UNAVAILABLE'; exit 0 }
    Write-Output 'ERROR no-recognizer'; exit 0
}
# Recognition callbacks stay in C#, not PowerShell runspaces. Audio is never
# written to a file or passed to any network service by this helper.
$Code = @'
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Speech.AudioFormat;
using System.Speech.Recognition;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

// WinMM owns capture separately from recognition: STOP closes the microphone
// before any transcription. All PCM stays in bounded process memory.
public sealed class KeybowPcmCapture : IDisposable {
    [StructLayout(LayoutKind.Sequential, Pack=2)]
    public struct Format {
        public ushort tag, channels;
        public uint rate, bytesPerSecond;
        public ushort alignment, bits, extra;
    }
    [StructLayout(LayoutKind.Sequential)]
    public struct Header {
        public IntPtr data;
        public uint size, recorded;
        public UIntPtr user;
        public uint flags, loops;
        public IntPtr next;
        public UIntPtr reserved;
    }
    [DllImport("winmm.dll")] static extern uint waveInOpen(out IntPtr handle, uint device, ref Format format, IntPtr callback, UIntPtr instance, uint flags);
    [DllImport("winmm.dll")] static extern uint waveInPrepareHeader(IntPtr h, IntPtr header, uint size);
    [DllImport("winmm.dll")] static extern uint waveInUnprepareHeader(IntPtr h, IntPtr header, uint size);
    [DllImport("winmm.dll")] static extern uint waveInAddBuffer(IntPtr h, IntPtr header, uint size);
    [DllImport("winmm.dll")] static extern uint waveInStart(IntPtr h);
    [DllImport("winmm.dll")] static extern uint waveInStop(IntPtr h);
    [DllImport("winmm.dll")] static extern uint waveInReset(IntPtr h);
    [DllImport("winmm.dll")] static extern uint waveInClose(IntPtr h);
    const int Chunk = 3200, Limit = 960000;
    readonly List<IntPtr> headers = new List<IntPtr>();
    readonly AutoResetEvent ready = new AutoResetEvent(false);
    readonly MemoryStream audio = new MemoryStream();
    IntPtr handle;
    int next;
    static readonly uint HeaderSize = (uint)Marshal.SizeOf(typeof(Header));
    static void Check(uint result) { if (result != 0) throw new InvalidOperationException("microphone"); }
    public static void ValidateLayout() {
        if (Marshal.SizeOf(typeof(Format)) != 18 || HeaderSize != (IntPtr.Size == 8 ? 48 : 32))
            throw new InvalidOperationException("Audio ABI mismatch");
    }
    public KeybowPcmCapture() {
        ValidateLayout();
        var format = new Format { tag=1, channels=1, rate=16000, bytesPerSecond=32000, alignment=2, bits=16, extra=0 };
        try {
            Check(waveInOpen(out handle, UInt32.MaxValue, ref format, ready.SafeWaitHandle.DangerousGetHandle(), UIntPtr.Zero, 0x00050000));
            for (int i=0; i<4; i++) {
                IntPtr ptr = Marshal.AllocHGlobal((int)HeaderSize);
                var header = new Header { data=Marshal.AllocHGlobal(Chunk), size=Chunk };
                Marshal.StructureToPtr(header,ptr,false);
                headers.Add(ptr);
                Check(waveInPrepareHeader(handle,ptr,HeaderSize));
                Check(waveInAddBuffer(handle,ptr,HeaderSize));
            }
            Check(waveInStart(handle));
        } catch { Dispose(); throw; }
    }
    public void Drain(bool requeue) {
        for (int count=0; count<headers.Count; count++) {
            IntPtr ptr = headers[next];
            Header header = (Header)Marshal.PtrToStructure(ptr,typeof(Header));
            if ((header.flags & 1) == 0) break;
            if (header.recorded > Chunk || audio.Length + header.recorded > Limit)
                throw new InvalidOperationException("limit");
            if (header.recorded != 0) {
                byte[] chunk = new byte[(int)header.recorded];
                Marshal.Copy(header.data,chunk,0,chunk.Length);
                audio.Write(chunk,0,chunk.Length);
                Array.Clear(chunk,0,chunk.Length);
            }
            if (requeue) Check(waveInAddBuffer(handle,ptr,HeaderSize));
            next = (next + 1) % headers.Count;
        }
    }
    public void Wait() { ready.WaitOne(20); Drain(true); }
    public byte[] Finish() {
        Check(waveInStop(handle));
        Check(waveInReset(handle));
        Drain(false);
        return audio.ToArray();
    }
    public void Dispose() {
        if (handle != IntPtr.Zero) {
            waveInStop(handle);
            waveInReset(handle);
            foreach (IntPtr ptr in headers) {
                Header header = (Header)Marshal.PtrToStructure(ptr,typeof(Header));
                // Never free a buffer that a broken driver still owns. The
                // isolated helper exits immediately on error, reclaiming it.
                if (waveInUnprepareHeader(handle,ptr,HeaderSize) == 0) {
                    Marshal.FreeHGlobal(header.data);
                    Marshal.FreeHGlobal(ptr);
                }
            }
            headers.Clear();
            uint result = waveInClose(handle);
            handle = IntPtr.Zero;
            ready.Dispose();
            audio.Dispose();
            Check(result);
        }
    }
}
public static class KeybowLocalDictation {
    static void Error(string code) { Console.WriteLine("ERROR " + code); }
    public static void Run() {
        byte[] pcm = null;
        try {
            var installed = SpeechRecognitionEngine.InstalledRecognizers();
            if (installed.Count == 0) { Error("no-recognizer"); return; }
            var info = installed.OrderByDescending(r => r.Culture.Equals(CultureInfo.CurrentUICulture))
                                .ThenByDescending(r => r.Culture.Equals(CultureInfo.CurrentCulture)).First();
            using (var engine = new SpeechRecognitionEngine(info)) {
                engine.LoadGrammar(new DictationGrammar());
                Console.WriteLine("AVAILABLE");
                if (Console.ReadLine() != "START") return;
                using (var capture = new KeybowPcmCapture()) {
                    Console.WriteLine("RECORDING " + info.Culture.Name);
                    var input = Task.Factory.StartNew(() => Console.ReadLine());
                    var deadline = DateTime.UtcNow.AddSeconds(30);
                    while (!input.IsCompleted) {
                        capture.Wait();
                        if (DateTime.UtcNow >= deadline) { Error("limit"); return; }
                    }
                    if (input.Result != "STOP") return;
                    pcm = capture.Finish();
                }
                Console.WriteLine("STOPPED");
                using (var stream = new MemoryStream(pcm)) {
                    engine.SetInputToAudioStream(stream,new SpeechAudioFormatInfo(16000,AudioBitsPerSample.Sixteen,AudioChannel.Mono));
                    var words = new List<string>();
                    int length = 0;
                    RecognitionResult result;
                    while ((result = engine.Recognize()) != null) {
                        length += result.Text.Length + 1;
                        if (length > 6000) { Error("text-limit"); return; }
                        words.Add(result.Text);
                    }
                    engine.SetInputToNull();
                    Console.WriteLine("TEXT " + Convert.ToBase64String(Encoding.UTF8.GetBytes(String.Join(" ",words).Trim())));
                }
            }
        } catch (UnauthorizedAccessException) { Error("permission"); }
          catch (InvalidOperationException e) { Error(e.Message == "limit" ? "limit" : "microphone"); }
          catch { Error("engine"); }
        finally { if (pcm != null) Array.Clear(pcm,0,pcm.Length); }
    }
}
'@
Add-Type -TypeDefinition $Code -ReferencedAssemblies @($SpeechAssembly, 'System.dll', 'System.Core.dll')
if ($Mode -eq 'Smoke') { [KeybowPcmCapture]::ValidateLayout(); Write-Output 'COMPILED'; exit 0 }
[KeybowLocalDictation]::Run()
