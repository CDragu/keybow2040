"""Streaming Markdown on Qt's text renderer with all external resources blocked."""
from collections import OrderedDict
import html
import re
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import QTextBrowser


class SafeDocument(QTextDocument):
    def loadResource(self, resource_type, name):
        # Markdown is untrusted display text. Never fetch remote images, local
        # file URLs, stylesheets or other resources from assistant output.
        return None


class ChatView(QTextBrowser):
    def __init__(self):
        super().__init__()
        self.setDocument(SafeDocument(self))
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.cache = OrderedDict()
        self.signature = None
        self.document().setDefaultStyleSheet('pre,code {font-family: Consolas, monospace;} h3 {color:#277888;}')

    def markdown(self, source):
        if source in self.cache:
            self.cache.move_to_end(source)
            return self.cache[source]
        doc = SafeDocument()
        doc.setMarkdown(source, QTextDocument.MarkdownDialectGitHub | QTextDocument.MarkdownNoHTML)
        body = re.search(r'<body[^>]*>(.*)</body>',doc.toHtml(),re.S).group(1)
        self.cache[source] = body
        while len(self.cache) > 64:
            self.cache.popitem(last=False)
        return body

    def render_chat(self, entries, *, key=None, fallback='', switched=False):
        signature = (key,repr(entries),fallback)
        if signature == self.signature and not switched:
            return
        self.signature = signature
        bar = self.verticalScrollBar()
        position = bar.value()
        follow = switched or position >= bar.maximum()-2
        if not entries:
            content = self.markdown(fallback)
        else:
            blocks = []
            for turn in entries:
                manifest = ''.join('<p style="color:#53717a">Attachment: '+html.escape(row['name'])+
                    f" ({row['kind']}, {row['size']} bytes)</p>" for row in turn.get('attachments',[]))
                prompt = html.escape(turn['prompt']).replace('\n','<br>')
                blocks.append('<h3>You</h3><div style="background-color:#e0f4ed">'+prompt+'</div>'+manifest+
                    '<h3>Assistant</h3>'+self.markdown(turn['output'])+
                    '<p style="color:#53717a">'+html.escape(turn['state']+' · '+turn['outcome'])+'</p><hr>')
            content = ''.join(blocks)
        self.setHtml(content)
        bar.setValue(bar.maximum() if follow else position)
