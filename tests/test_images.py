"""A tool's images for a model that can't take them in a tool turn (`middleware.images.ChatImages`): moved into a user
turn as `image_url`, as many as the model takes a prompt, the latest kept; none for a model that sees none; left as
they are for a model that takes them in tool turns. Omni's card says how many (vLLM's --limit-mm-per-prompt)."""

from types import SimpleNamespace

import pytest

pytest.importorskip("deepagents")

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage  # noqa: E402

from agent_harness.context import FLEET  # noqa: E402
from agent_harness.context.fleet import chat_model, deployed  # noqa: E402
from agent_harness.middleware.images import ChatImages  # noqa: E402

OMNI = "nemotron-3-nano-omni"


def photo(n):
    return {"type": "image", "base64": f"PHOTO{n}", "mime_type": "image/jpeg"}


def read(n, call):
    return ToolMessage(content=[photo(n)], tool_call_id=call, additional_kwargs={"read_file_path": f"/photos/w42/p{n}.jpg"})


def asked(n, call):
    return AIMessage(content="", tool_calls=[{"id": call, "name": "read_file", "args": {"file_path": f"/photos/w42/p{n}.jpg"}}])


def sent(messages, images_per_prompt=None, **profile):
    """The messages the model gets, through ChatImages, from a model with `profile`."""
    seen = []
    request = SimpleNamespace(model=SimpleNamespace(profile=profile, images_per_prompt=images_per_prompt),
                              messages=messages,
                              override=lambda **changes: SimpleNamespace(**{**vars(request), **changes}))
    ChatImages().wrap_model_call(request, lambda r: seen.append(r.messages) or "reply")
    return seen[0]


def images(message):
    return [b["image_url"]["url"] for b in message.content if isinstance(b, dict) and b.get("type") == "image_url"]


def texts(message):
    return [b["text"] for b in message.content if isinstance(b, dict) and b.get("type") == "text"]


def test_a_tool_image_moves_into_a_user_turn_after_the_tool_turn():
    out = sent([HumanMessage("What does page 1 say?"), asked(1, "c1"), read(1, "c1")], image_inputs=True)
    assert [type(m).__name__ for m in out] == ["HumanMessage", "AIMessage", "ToolMessage", "HumanMessage"]
    assert texts(out[2]) == ["[the image is in the next message]"] and images(out[2]) == []
    assert images(out[3]) == ["data:image/jpeg;base64,PHOTO1"] and "/photos/w42/p1.jpg:" in texts(out[3])
    both = sent([asked(1, "c1"), read(1, "c1"), read(2, "c2")], image_inputs=True)     # one run of tool turns
    assert [type(m).__name__ for m in both] == ["AIMessage", "ToolMessage", "ToolMessage", "HumanMessage"]
    assert images(both[3]) == ["data:image/jpeg;base64,PHOTO1", "data:image/jpeg;base64,PHOTO2"]
    mine = sent([HumanMessage(content=[{"type": "text", "text": "This one."}, photo(9)])], image_inputs=True)
    assert images(mine[0]) == ["data:image/jpeg;base64,PHOTO9"]                       # a user's own, as image_url


def test_only_as_many_as_the_model_takes_the_latest_kept():
    turns = [HumanMessage(content=[{"type": "text", "text": "Page 1:"}, photo(1)]),
             asked(2, "c2"), read(2, "c2"), asked(3, "c3"), read(3, "c3")]
    out = sent(turns, image_inputs=True, images_per_prompt=2)
    assert images(out[0]) == [] and "[an image: shown earlier, not repeated here]" in texts(out[0])
    assert [images(m) for m in out if isinstance(m, HumanMessage)][1:] == [["data:image/jpeg;base64,PHOTO2"],
                                                                          ["data:image/jpeg;base64,PHOTO3"]]
    blind = sent(turns, image_inputs=False)                                            # a text-only model
    assert all(images(m) == [] for m in blind if isinstance(m, HumanMessage))
    assert "[an image: this model doesn't see images]" in texts(blind[-1])
    same = [asked(1, "c1"), read(1, "c1")]
    assert sent(same, image_inputs=True, image_tool_message=True) is same               # takes them in tool turns


def test_omnis_card_says_how_many_and_its_model_says_so():
    assert FLEET[OMNI].images_per_prompt == 2 and FLEET["nemotron-3.5-lightning"].images_per_prompt is None
    assert deployed(FLEET[OMNI], {"model": OMNI, "images_per_prompt": 4}).images_per_prompt == 4
    omni = chat_model(FLEET[OMNI])
    assert omni.profile["image_inputs"] and not omni.profile["image_tool_message"] and omni.images_per_prompt == 2
    assert not chat_model(FLEET["nemotron-3.5-lightning"]).profile["image_inputs"]
