"""Documents people attach to a message are kept in the agent's knowledge base, where `search_knowledge` finds them.

An attachment is a LangChain file block, `{"type": "file", "base64", "mime_type", "extras": {"filename"}}`, which
`content_blocks` reads from whatever format the client sent, or a `text-plain` block. When a run starts with a
person's message, each attached document with text (`backend.documents.text_of`: a text file, a PDF's text) is
written under `/knowledge/uploads/` through the agent's `HarnessBackend`, where `VectorBackend` indexes it passage
by passage, in parts of at most the backend's file limit. Its block in the message becomes a note naming the files,
so the model reads it with `read_file` and finds it with `search_knowledge`, and the checkpoint doesn't carry the
file. A file with no text to read (a scan, an image) stays in the message as it came; one that can't be kept stays
too, with a note saying why.
"""

import base64
import binascii

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import HumanMessage

from agent_harness.backend.documents import file_name, is_text, part_names, pieces, text_of

UPLOADS = "/knowledge/uploads/"


def document(block):
    """`(name, text, plain)` for an attached document with text, else None. `plain`: it was a text file, kept under
    its own name; otherwise its text was read from another kind (a PDF) and is kept as `<name>.txt`."""
    if not isinstance(block, dict):
        return None
    normal = HumanMessage(content=[block]).content_blocks
    normal = normal[0] if len(normal) == 1 else {}
    name = (normal.get("extras") or {}).get("filename") or normal.get("filename")
    if normal.get("type") == "text-plain" and isinstance(normal.get("text"), str):
        return name, normal["text"], True
    if normal.get("type") != "file" or not isinstance(normal.get("base64"), str):
        return None
    try:
        data = base64.b64decode(normal["base64"], validate=True)
    except (ValueError, binascii.Error):
        return None
    text = text_of(normal.get("mime_type"), data)
    return (name, text, is_text(normal.get("mime_type"))) if text is not None else None


class KeepUploads(AgentMiddleware):
    """Keeps the documents attached to a run's first message under `prefix`, through `backend`."""

    def __init__(self, backend, prefix=UPLOADS):
        super().__init__()
        self.backend, self.prefix = backend, prefix
        self.limit = getattr(backend, "max_file_bytes", 128 * 1024)

    def _found(self, state):
        """The message the run starts with, and its documents as `(index, name, [(path, text)])`."""
        messages = state.get("messages") or []
        message = messages[-1] if messages else None
        if not isinstance(message, HumanMessage) or not isinstance(message.content, list) or not message.id:
            return None, []
        found, taken = [], set()
        for index, block in enumerate(message.content):
            attached = document(block)
            if attached is None:
                continue
            name, text, as_text = attached
            name = file_name(name, f"attachment-{index + 1}")
            name = name if as_text else f"{name}.txt"
            while name in taken:
                name = f"{index + 1}-{name}"
            taken.add(name)
            parts = pieces(text, self.limit)
            found.append((index, name, [(self.prefix + n, p) for n, p in zip(part_names(name, len(parts)), parts,
                                                                             strict=True)]))
        return message, found

    def _kept(self, message, found, replies):
        content, notes, replies = list(message.content), [], iter(replies)
        for index, name, files in found:
            errors = [r.error for r in (next(replies) for _ in files) if r.error]
            if errors:
                notes.append({"type": "text", "text": f"[{name} was attached but not kept in the knowledge base: "
                                                      f"{errors[0]}]"})
                continue
            paths = ", ".join(path for path, _ in files)
            content[index] = {"type": "text", "text": f"[Attached {name}, kept at {paths}: read it with read_file, "
                                                      "or find its passages with search_knowledge.]"}
        return {"messages": [message.model_copy(update={"content": content + notes})]}

    def before_agent(self, state, runtime):
        message, found = self._found(state)
        if not found:
            return None
        files = [(path, text.encode()) for _, _, kept in found for path, text in kept]
        return self._kept(message, found, self.backend.upload_files(files))

    async def abefore_agent(self, state, runtime):
        message, found = self._found(state)
        if not found:
            return None
        files = [(path, text.encode()) for _, _, kept in found for path, text in kept]
        return self._kept(message, found, await self.backend.aupload_files(files))
