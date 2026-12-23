"""Local knowledge index. The platform supplies one instance per authorized workspace."""

import hashlib
import heapq
import re
import unicodedata
from pathlib import PurePath
from threading import RLock


def terms(text):
    return frozenset(re.findall(r"\w+", text.casefold()))


class Knowledge:
    def __init__(self, workspace_id):
        self.workspace_id = workspace_id
        self._documents = {}
        self._lock = RLock()

    def index(self, document_id, name, raw):
        if PurePath(name).suffix.lower() not in {".md", ".txt"} or len(raw) > 2 * 1024**2:
            raise ValueError("Нужен MD или TXT до 2 МиБ.")
        text = unicodedata.normalize("NFC", raw.decode("utf-8-sig"))
        text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not text or "\x00" in text:
            raise ValueError("Нужен непустой текст UTF-8.")
        digest = hashlib.sha256(text.encode()).hexdigest()
        with self._lock:
            for existing, (version, _) in self._documents.items():
                if version == digest:
                    if existing != document_id and document_id in self._documents:
                        raise ValueError("Версия уже существует в другом документе.")
                    return existing
            chunks = []
            for paragraph in re.split(r"\n[ \t]*\n+", text):
                for start in range(0, len(paragraph), 1200):
                    part = paragraph[start:start + 1200].strip()
                    if part:
                        chunks.append((part, terms(part)))
            self._documents[document_id] = digest, chunks
        return document_id

    def delete(self, document_id):
        with self._lock:
            self._documents.pop(document_id, None)

    def search(self, query):
        words = terms(query)

        def matches():
            for doc, (digest, chunks) in self._documents.items():
                for ordinal, (text, tokens) in enumerate(chunks, 1):
                    score = len(words & tokens)
                    if score:
                        yield -score, doc, ordinal, digest, text
        with self._lock:
            hits = heapq.nsmallest(5, matches())
        return [dict(documentId=doc, digest=digest, ordinal=n, text=text)
                for _, doc, n, digest, text in hits]
