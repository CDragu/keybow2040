"""Software-only context previews, prompt library and pinned activity/diff views."""
from dataclasses import dataclass
from pathlib import Path
import sqlite3

from PySide6.QtCore import Qt, QByteArray, QBuffer, QIODevice, QTimer
from PySide6.QtGui import QCursor, QGuiApplication, QImageReader, QPixmap, QSyntaxHighlighter, QTextCharFormat, QColor
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout)
from desktop.attachments import Attachment, MAX_IMAGE, MAX_TEXT
from desktop.workspace_theme import STYLE, readable_font


def decode_image(data):
    if len(data) > 8_000_000:
        raise ValueError('Choose an image under 8 MB before preview conversion.')
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.ReadOnly)
    reader = QImageReader(buffer)
    if bytes(reader.format()).lower() not in (b'png',b'jpg',b'jpeg'):
        raise ValueError('Choose a PNG or JPEG image.')
    size = reader.size()
    if not size.isValid() or size.width()*size.height() > 16_000_000:
        raise ValueError('Images must be at most 16 million pixels.')
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        raise ValueError('The image could not be decoded.')
    return image


def image_snapshot(name, data):
    image = decode_image(data)
    image = image.scaled(1600,1200,Qt.KeepAspectRatio,Qt.SmoothTransformation)
    for format, quality in (('PNG',-1),('JPEG',80)):
        out = QByteArray()
        stream = QBuffer(out)
        stream.open(QIODevice.WriteOnly)
        if image.save(stream,format,quality) and len(out) <= MAX_IMAGE:
            return Attachment(name,'image','image/png' if format == 'PNG' else 'image/jpeg',bytes(out))
    raise ValueError('The converted image still exceeds 512 KB. Crop or reduce it first.')


@dataclass(frozen=True)
class ContextTarget:
    runtime: object
    chat_id: str
    run_id: int
    generation: int


class RichContext:
    def __init__(self, controller):
        self.c = controller
        self.dialogs = {}

    def retain(self, kind, dialog):
        old = self.dialogs.get(kind)
        if old:
            old.hide()
            old.deleteLater()
        self.dialogs[kind] = dialog

    def target(self):
        c = self.c
        return ContextTarget(c.current_runtime,c.chat_id,c.session.run_id,c.real_backend.generation) if c.chat_id else None

    def valid(self, target):
        c = self.c
        return (target is not None and not c.closed and not c.debug._session_locked and not c.history_error
            and c.chat_id == target.chat_id and c.current_runtime is target.runtime and not c.busy
            and c.session.run_id == target.run_id and c.real_backend.generation == target.generation
            and not c.dictation.active and not c.current_chat['archived'] and not c.current_chat['readonly_reason'])

    def open_context(self):
        if not self.valid(self.target()):
            return self.c._workspace_failure('Select an idle editable chat before opening attachments and prompts.')
        dialog = ContextDialog(self,self.target())
        self.retain('context',dialog)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog

    def open_activity(self):
        if not self.c.chat_id or self.c.closed or self.c.debug._session_locked:
            return self.c._workspace_failure('Select a saved chat to view its reported activity.')
        dialog = ActivityDialog(self,self.c.chat_id,self.c.current_runtime)
        self.retain('activity',dialog)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog

    def close(self):
        for dialog in self.dialogs.values():
            dialog.hide()


class ContextDialog(QDialog):
    def __init__(self, service, target):
        super().__init__()
        self.service, self.c, self.target = service, service.c, target
        self.candidate = None
        self.setWindowTitle('Keybow · Context for '+self.c.history.chat(target.chat_id)['title'])
        self.setFont(readable_font()); self.setStyleSheet(STYLE)
        self.resize(820,600)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        from PySide6.QtWidgets import QWidget
        files = QWidget(); self.tabs.addTab(files,'Attachments')
        page = QVBoxLayout(files)
        self.files = QListWidget()
        self.files.currentItemChanged.connect(self.show_attachment)
        page.addWidget(self.files)
        row = QHBoxLayout()
        for title,method in (('Add file…',self.pick_file),('Capture screen…',self.capture_screen),('Remove',self.remove)):
            button = QPushButton(title); button.clicked.connect(method); row.addWidget(button)
        page.addLayout(row)
        self.preview = QPlainTextEdit(); self.preview.setReadOnly(True)
        self.preview.setAccessibleName('Attachment snapshot text preview')
        self.preview.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.preview.setMinimumHeight(130)
        page.addWidget(self.preview,1)
        self.image = QLabel(); self.image.setAlignment(Qt.AlignCenter); self.image.setMaximumHeight(230)
        page.addWidget(self.image)
        self.attach = QPushButton('Attach this preview')
        self.attach.clicked.connect(self.commit_candidate)
        page.addWidget(self.attach)
        self.note = QLabel('Review snapshots here. Only explicitly attached context is included when you press Send.')
        self.note.setWordWrap(True); self.note.setTextFormat(Qt.PlainText)
        page.addWidget(self.note)
        prompts = QWidget(); self.tabs.addTab(prompts,'Prompt library')
        pp = QVBoxLayout(prompts)
        self.prompts = QListWidget(); self.prompts.currentItemChanged.connect(self.show_template)
        pp.addWidget(self.prompts)
        self.title = QLineEdit(); self.title.setPlaceholderText('Prompt title')
        self.body = QPlainTextEdit(); self.body.setPlaceholderText('Write a reusable prompt. Insertion never sends it.')
        pp.addWidget(self.title); pp.addWidget(self.body,1)
        pr = QHBoxLayout()
        for title,method in (('Save new',self.save_new),('Update',self.update_template),('Delete',self.delete_template),('Insert into draft',self.insert_template)):
            button = QPushButton(title); button.clicked.connect(method); pr.addWidget(button)
        pp.addLayout(pr)
        self.prompt_note = QLabel(); self.prompt_note.setWordWrap(True); self.prompt_note.setTextFormat(Qt.PlainText)
        pp.addWidget(self.prompt_note)
        self.refresh_lists()
        self.c.changed.connect(self.check_target)

    def check_target(self):
        if self.c.closed or self.c.debug._session_locked:
            self.hide()
            return
        try:
            self.c.history.chat(self.target.chat_id)
        except (ValueError,sqlite3.Error):
            self.candidate = None; self.preview.clear(); self.image.clear(); self.hide()

    def editable(self):
        if not self.service.valid(self.target):
            self.note.setText('The target changed or became busy. Reopen Context for the selected idle chat.')
            self.prompt_note.setText(self.note.text())
            return False
        return True

    def refresh_lists(self):
        self.files.clear()
        for row in self.c.history.attachment_rows(self.target.chat_id):
            item = QListWidgetItem(f"{row['name']} · {row['kind']} · {row['size']} bytes")
            item.setData(Qt.UserRole,row['id']); self.files.addItem(item)
        self.prompts.clear()
        for row in self.c.history.templates():
            item = QListWidgetItem(row['title']); item.setData(Qt.UserRole,row); self.prompts.addItem(item)
        self.attach.setEnabled(self.candidate is not None)

    def offer(self, item):
        if not self.editable(): return
        self.candidate = item
        self.show_snapshot(item)
        self.attach.setEnabled(True)
        self.note.setText(f'Preview only: {item.name} · {len(item.payload)} bytes · SHA-256 {item.digest}\nPress Attach this preview to include these exact bytes.')

    def pick_file(self):
        if not self.editable(): return
        path,_ = QFileDialog.getOpenFileName(self,'Preview file attachment','','Text/code or image files (*)')
        if path:
            try:
                file = Path(path)
                if not file.is_file() or file.stat().st_size > 8_000_000:
                    raise ValueError('Choose a regular text/image file under 8 MB.')
                with file.open('rb') as stream:
                    data = stream.read(8_000_001)
                if data.startswith((b'\x89PNG\r\n\x1a\n',b'\xff\xd8\xff')):
                    item = image_snapshot(file.name,data)
                else:
                    item = Attachment(file.name,'text','text/plain',data)
                self.offer(item)
            except (OSError,ValueError) as exc:
                self.note.setText(str(exc))

    def capture_screen(self):
        if not self.editable(): return
        review = self.c.workspace_input.review.dialog
        if review and review.isVisible():
            self.note.setText('Close the visible review before taking a screenshot.'); return
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if not screen: return
        windows = [w for w in (self,self.c.workspace,self.c.quick.dialog) if w and w.isVisible()]
        for window in windows: window.hide()
        QTimer.singleShot(200,self,lambda: self.finish_capture(screen,windows))

    def finish_capture(self,screen,windows):
        # Only an explicit click captures a monitor; restore after the snapshot,
        # without a hidden Keybow window appearing in the attachment itself.
        if not self.service.valid(self.target):
            if not self.c.closed and not self.c.debug._session_locked:
                for window in windows: window.show()
            return
        try:
            pixmap = screen.grabWindow(0)
        except RuntimeError:
            pixmap = QPixmap()
        finally:
            if not self.c.closed and not self.c.debug._session_locked:
                for window in windows:
                    was = window.testAttribute(Qt.WA_ShowWithoutActivating)
                    window.setAttribute(Qt.WA_ShowWithoutActivating,True); window.show()
                    window.setAttribute(Qt.WA_ShowWithoutActivating,was)
        data = QByteArray(); stream = QBuffer(data); stream.open(QIODevice.WriteOnly)
        if pixmap.isNull() or not pixmap.save(stream,'PNG'):
            self.note.setText('Screen capture unavailable. Attach an image file instead.')
            return
        try:
            self.offer(image_snapshot('screenshot.png',bytes(data)))
        except ValueError as exc: self.note.setText(str(exc))

    def show_snapshot(self, snapshot):
        self.preview.setVisible(snapshot.kind == 'text'); self.image.setVisible(snapshot.kind == 'image')
        if snapshot.kind == 'text':
            self.preview.setPlainText(snapshot.payload.decode('utf-8-sig'))
        else:
            pixmap = QPixmap.fromImage(decode_image(snapshot.payload))
            self.image.setPixmap(pixmap.scaled(680,220,Qt.KeepAspectRatio,Qt.SmoothTransformation))

    def show_attachment(self,current,previous):
        if current:
            try:
                item = self.c.history.attachment(self.target.chat_id,current.data(Qt.UserRole))
                self.candidate = None; self.attach.setEnabled(False); self.show_snapshot(item)
                self.note.setText(f'Attached snapshot · {item.name} · SHA-256 {item.digest}')
            except (ValueError,sqlite3.Error) as exc: self.note.setText(str(exc))

    def commit_candidate(self):
        if not self.candidate or not self.editable(): return False
        try:
            self.c.history.add_attachment(self.target.chat_id,self.candidate)
            self.candidate = None; self.attach.setEnabled(False)
            self.c.history_revision += 1; self.refresh_lists(); self.c.changed.emit()
            self.note.setText('Snapshot attached. Review the request and explicitly Send when ready.')
            return True
        except (ValueError,sqlite3.Error) as exc:
            self.note.setText(str(exc)); return False

    def remove(self):
        item = self.files.currentItem()
        if item and self.editable():
            try:
                self.c.history.remove_attachment(self.target.chat_id,item.data(Qt.UserRole))
                self.c.history_revision += 1; self.refresh_lists(); self.c.changed.emit()
                self.preview.clear(); self.image.clear(); self.note.setText('Attachment removed from this draft.')
            except sqlite3.Error as exc: self.note.setText(str(exc))

    def show_template(self,current,previous):
        if current:
            row = current.data(Qt.UserRole)
            self.title.setText(row['title']); self.body.setPlainText(row['body'])

    def store_template(self,identity=None):
        if self.c.closed or self.c.debug._session_locked: return
        try:
            self.c.history.save_template(self.title.text(),self.body.toPlainText(),identity)
            self.refresh_lists(); self.prompt_note.setText('Saved locally. Insert only edits a draft; it never sends.')
        except (ValueError,sqlite3.Error) as exc: self.prompt_note.setText(str(exc))

    def save_new(self): self.store_template()
    def update_template(self):
        item = self.prompts.currentItem()
        if item: self.store_template(item.data(Qt.UserRole)['id'])
    def delete_template(self):
        item = self.prompts.currentItem()
        if item and not self.c.closed and not self.c.debug._session_locked:
            try:
                self.c.history.delete_template(item.data(Qt.UserRole)['id']); self.refresh_lists()
            except sqlite3.Error as exc: self.prompt_note.setText(str(exc))
    def insert_template(self):
        if self.editable() and self.body.toPlainText().strip():
            old = self.c.history.chat(self.target.chat_id)['draft']
            if self.c.save_chat_draft(self.target.chat_id,old + ('\n\n' if old else '') + self.body.toPlainText()):
                self.c.changed.emit(); self.prompt_note.setText('Inserted into the captured draft. Review it before Send.')

    def reject(self): self.hide()
    def closeEvent(self,event): event.ignore(); self.hide()


class DiffHighlighter(QSyntaxHighlighter):
    def highlightBlock(self,text):
        color = '#26734b' if text.startswith('+') else '#a72a3b' if text.startswith('-') else '#277888' if text.startswith('@@') else None
        if color:
            format = QTextCharFormat(); format.setForeground(QColor(color)); self.setFormat(0,len(text),format)


class ActivityDialog(QDialog):
    def __init__(self,service,chat_id,runtime):
        super().__init__()
        self.service,self.c,self.chat_id,self.runtime = service,service.c,chat_id,runtime
        self.signature = None
        self.snapshot_preview = None
        self.setWindowTitle('Keybow · Reported activity · '+self.c.history.chat(chat_id)['title'])
        self.setFont(readable_font()); self.setStyleSheet(STYLE); self.resize(840,620)
        layout = QVBoxLayout(self)
        note = QLabel('Read-only Codex reports, pinned to this chat/turn. This viewer cannot approve or apply changes.\nActivity summaries are bounded; the diff may be truncated at 200,000 characters.')
        note.setWordWrap(True); layout.addWidget(note)
        self.turns = QComboBox(); self.turns.currentIndexChanged.connect(self.render); layout.addWidget(self.turns)
        self.attachments = QComboBox(); self.attachments.currentIndexChanged.connect(self.view_attachment)
        layout.addWidget(self.attachments)
        self.activity = QTreeWidget(); self.activity.setHeaderLabels(['Tool / status','Reported action'])
        self.activity.setColumnWidth(0,250)
        layout.addWidget(self.activity,1)
        self.diff = QPlainTextEdit(); self.diff.setReadOnly(True); self.diff.setAccessibleName('Reported unified diff')
        self.diff.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.highlighter = DiffHighlighter(self.diff.document()); layout.addWidget(self.diff,2)
        for index,turn in enumerate(self.c.history.turns(chat_id),1):
            self.turns.addItem(f'Turn {index} · {turn["state"]}',turn['id'])
        self.turns.setCurrentIndex(self.turns.count()-1)
        self.c.changed.connect(self.render); self.render()

    def render(self):
        if self.c.closed or self.c.debug._session_locked:
            self.hide(); return
        try:
            self.c.history.chat(self.chat_id)
        except (ValueError,sqlite3.Error):
            self.activity.clear(); self.diff.clear(); self.hide(); return
        turn = self.turns.currentData()
        if not turn: return
        if self.runtime.active_turn and self.runtime.active_turn[1] == turn:
            activity,diff = self.runtime.session.activities,self.runtime.session.diff
        else:
            activity,diff = self.c.history.details(self.chat_id,turn)
        rows = self.c.history.attachment_rows(self.chat_id,turn)
        signature = (repr(activity),diff,repr(rows))
        if signature == self.signature: return
        self.signature = signature
        self.attachments.clear(); self.attachments.addItem('View sent attachment…',None)
        for row in rows: self.attachments.addItem(row['name'],row['id'])
        self.activity.clear()
        for entry in activity:
            item = QTreeWidgetItem([entry['kind']+' · '+entry['status'],entry['summary']])
            item.addChild(QTreeWidgetItem(['Details',entry['detail']]))
            self.activity.addTopLevelItem(item)
        bar = self.diff.verticalScrollBar(); position = bar.value()
        self.diff.setPlainText(diff or 'No diff has been reported for this turn.'); bar.setValue(position)

    def view_attachment(self,index):
        key = self.attachments.currentData()
        if not key or self.c.closed or self.c.debug._session_locked: return
        try:
            item = self.c.history.attachment(self.chat_id,key)
            preview = QDialog(self)
            preview.setWindowTitle('Sent snapshot · '+item.name)
            preview.setAttribute(Qt.WA_DeleteOnClose)
            layout = QVBoxLayout(preview)
            description = QLabel(f'Read-only sent snapshot · {item.name}\nSHA-256 {item.digest}')
            description.setTextFormat(Qt.PlainText); description.setWordWrap(True); layout.addWidget(description)
            if item.kind == 'text':
                view = QPlainTextEdit(); view.setReadOnly(True); view.setPlainText(item.payload.decode('utf-8-sig'))
            else:
                view = QLabel(); view.setPixmap(QPixmap.fromImage(decode_image(item.payload)).scaled(700,480,Qt.KeepAspectRatio,Qt.SmoothTransformation))
            layout.addWidget(view)
            preview.resize(760,520)
            if self.snapshot_preview:
                try: self.snapshot_preview.hide(); self.snapshot_preview.deleteLater()
                except RuntimeError: pass
            self.snapshot_preview = preview; preview.show()
        except (sqlite3.Error,ValueError) as exc: self.diff.setPlainText(str(exc))

    def hideEvent(self,event):
        if self.snapshot_preview:
            try: self.snapshot_preview.hide()
            except RuntimeError: pass
        super().hideEvent(event)

    def reject(self): self.hide()
    def closeEvent(self,event): event.ignore(); self.hide()
