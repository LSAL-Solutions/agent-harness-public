"""Images in a run, as an OpenAI-compatible server's chat template takes them (Omni on vLLM).

Deep Agents takes images as standard content blocks (docs.langchain.com/oss/python/deepagents/multimodal): in the
messages a run starts with, `{"type": "image", "base64", "mime_type"}`, as Axis Learning sends a photo of a page; and
in a tool's result, as `read_file` returns an image file. ChatNVIDIA sends both on as they are, and vLLM refuses both
(measured 2026-10-12): a standard block anywhere ("Unsupported chat content part type: 'image'", HTTP 400), and any
image in a tool turn (HTTP 400 for the block, 500 for `image_url`: Omni's chat template has no image slot there).
So at each model call, unless the model's profile says it takes images in tool turns (`image_tool_message`):

- a user turn's image blocks become `image_url` (a data URL for base64), which vLLM puts into the chat template;
- each run of tool turns' images moves into one user turn after it, as `image_url`, each after a line naming where it
  came from; the tool turn says where they went.

A server takes so many images a prompt (the model's `images_per_prompt`, `FleetChat`'s from the card: vLLM's
`--limit-mm-per-prompt`; Omni's is 2): the latest are kept, and each earlier one becomes a line naming it. A model
that takes no images (`image_inputs` false) gets that line for every image. Only the request changes: the thread keeps
its messages as they were. Innermost (`agents.capabilities.Routing`), so it sees the model the call goes to.
"""

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import HumanMessage, ToolMessage


def _image_url(block):
    """The URL an image block points at, a data URL for base64; None for anything that isn't an image."""
    if not isinstance(block, dict):
        return None
    if block.get("type") == "image_url":
        found = block.get("image_url")
        return found.get("url") if isinstance(found, dict) else found
    if block.get("type") == "image":
        if block.get("base64") or block.get("data"):
            return f"data:{block.get('mime_type') or 'image/png'};base64,{block.get('base64') or block.get('data')}"
        return block.get("url")
    return None


def _blocks(content):
    return [{"type": "text", "text": content}] if isinstance(content, str) else list(content or [])


def _moved(messages):
    """Each run of tool turns with its images in a user turn after it; user turns' images as `image_url`. Images
    come back as `(label, url)` in the order the model reads them."""
    out, pending = [], []

    def flush():
        if pending:
            parts = [{"type": "text", "text": "The images the tool calls above returned:"}]
            for label, url in pending:
                parts += [{"type": "text", "text": label}, {"type": "image_url", "image_url": {"url": url}}]
            out.append(HumanMessage(content=parts))
            pending.clear()

    for message in messages:
        if not isinstance(message, ToolMessage):
            flush()
        if isinstance(message, ToolMessage) and not isinstance(message.content, str):
            kept, images = [], []
            for block in _blocks(message.content):
                url = _image_url(block)
                if url is None:
                    kept.append(block)
                else:
                    images.append(url)
            if images:
                where = (message.additional_kwargs or {}).get("read_file_path") or message.name or "the tool"
                labels = [f"{where}:" if len(images) == 1 else f"{where} ({n} of {len(images)}):"
                          for n in range(1, len(images) + 1)]
                note = f"[{'the image is' if len(images) == 1 else f'{len(images)} images are'} in the next message]"
                kept.append({"type": "text", "text": note})
                pending.extend(zip(labels, images, strict=True))
                message = message.model_copy(update={"content": kept})
        elif isinstance(message, HumanMessage) and not isinstance(message.content, str):
            content = [{"type": "image_url", "image_url": {"url": url}} if (url := _image_url(b)) else b
                       for b in message.content]
            message = message.model_copy(update={"content": content})
        out.append(message)
    flush()
    return out


def _limited(messages, allowed):
    """At most `allowed` images (None: any number), the latest; each image left out becomes a line naming it."""
    seen = 0
    out = []
    for message in reversed(messages):
        if isinstance(message, HumanMessage) and not isinstance(message.content, str):
            content, label = [], "an image"
            for block in reversed(message.content):
                if _image_url(block) is None:
                    content.append(block)
                    if isinstance(block, dict) and block.get("type") == "text":
                        label = block.get("text", "").rstrip(":") or label
                    continue
                seen += 1
                if allowed is None or seen <= allowed:
                    content.append(block)
                else:
                    shown = "this model doesn't see images" if allowed == 0 else "shown earlier, not repeated here"
                    content.append({"type": "text", "text": f"[an image: {shown}]"})
            message = message.model_copy(update={"content": list(reversed(content))})
        out.append(message)
    return list(reversed(out))


def _profile(model):
    found = getattr(model, "profile", None)
    return found if isinstance(found, dict) else {}


class ChatImages(AgentMiddleware):
    """A run's images as the model's chat template takes them, as many as it takes (see the module)."""

    def _request(self, request):
        profile = _profile(request.model)
        if profile.get("image_tool_message"):
            return request
        messages = _moved(request.messages)
        allowed = getattr(request.model, "images_per_prompt", None) if profile.get("image_inputs", True) else 0
        return request.override(messages=_limited(messages, allowed))

    def wrap_model_call(self, request, handler):
        return handler(self._request(request))

    async def awrap_model_call(self, request, handler):
        return await handler(self._request(request))
