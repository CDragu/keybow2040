"""Immutable, bounded attachment snapshots. Never execute or reread on Send."""
import base64
from dataclasses import dataclass
import hashlib

MAX_TEXT = 256_000
MAX_IMAGE = 512_000
MAX_TOTAL = 768_000
MAX_ATTACHMENTS = 4


@dataclass(frozen=True)
class Attachment:
    name: str
    kind: str
    mime: str
    payload: bytes

    def __post_init__(self):
        if (not isinstance(self.name,str) or not self.name.strip() or len(self.name) > 180
                or any(ord(c) < 32 or c in '/\\' for c in self.name)
                or type(self.payload) is not bytes or not self.payload):
            raise ValueError('Attachment needs a filename and non-empty snapshot.')
        if self.kind == 'text':
            if self.mime != 'text/plain' or len(self.payload) > MAX_TEXT:
                raise ValueError('Text attachments are limited to 256 KB of UTF-8.')
            try:
                text = self.payload.decode('utf-8-sig')
            except UnicodeError as exc:
                raise ValueError('Choose a UTF-8 text file or PNG/JPEG image.') from exc
            if any(ord(c) < 32 and c not in '\n\r\t' for c in text):
                raise ValueError('Binary/control-character files cannot be attached as text.')
        elif self.kind == 'image':
            if len(self.payload) > MAX_IMAGE or not (
                    self.mime == 'image/png' and self.payload.startswith(b'\x89PNG\r\n\x1a\n')
                    or self.mime == 'image/jpeg' and self.payload.startswith(b'\xff\xd8\xff')):
                raise ValueError('Choose a valid PNG/JPEG snapshot under 512 KB.')
        else:
            raise ValueError('Unsupported attachment kind.')

    @property
    def digest(self):
        return hashlib.sha256(self.payload).hexdigest()

    def wire(self):
        if self.kind == 'image':
            return {'type':'image','url':f'data:{self.mime};base64,' + base64.b64encode(self.payload).decode('ascii')}
        return {'type':'text','text':f'User-attached UTF-8 file: {self.name}\n'
                f'SHA-256: {self.digest}\n<attached-file>\n{self.payload.decode("utf-8-sig")}\n</attached-file>'}


def validate_batch(attachments):
    if len(attachments) > MAX_ATTACHMENTS or sum(len(a.payload) for a in attachments) > MAX_TOTAL:
        raise ValueError('Use at most four attachments and 768 KB of total snapshot data.')
    if len({a.digest for a in attachments}) != len(attachments):
        raise ValueError('This snapshot is already attached.')
    return attachments


def validate_wire(inputs):
    import json
    if not isinstance(inputs,list) or len(inputs) > MAX_ATTACHMENTS:
        raise ValueError('Invalid attachment inputs.')
    for item in inputs:
        if not isinstance(item,dict):
            raise ValueError('Invalid attachment input.')
        if item.get('type') == 'text' and set(item) == {'type','text'}:
            if not isinstance(item['text'],str) or len(item['text']) > MAX_TEXT + 512:
                raise ValueError('Text attachment input is too large.')
        elif item.get('type') == 'image' and set(item) == {'type','url'}:
            if not isinstance(item['url'],str) or len(item['url']) > 700000:
                raise ValueError('Image attachment input is invalid.')
            prefix, separator, data = item['url'].partition(';base64,')
            if not separator or prefix not in ('data:image/png','data:image/jpeg'):
                raise ValueError('Only previewed embedded PNG/JPEG snapshots can be sent.')
            Attachment('image','image',prefix[5:],base64.b64decode(data,validate=True))
        else:
            raise ValueError('Unsupported attachment input.')
    encoded = json.dumps(inputs,ensure_ascii=False)
    if len(encoded.encode('utf-8')) > 1_600_000:
        raise ValueError('Attachment request is too large.')
    return json.loads(encoded)  # detach from later caller mutations
