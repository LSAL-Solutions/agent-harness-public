# The harness platform image: agent_harness and the libraries its agents run on. agent-protocol's server image is
# built on it (FROM this image) and serves the harness's agents; the board's schema job runs
# `python -m agent_harness.backend.board setup` in it.
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
# read_documents reads Word and PowerPoint files through NeMo Retriever, which turns them into PDFs with LibreOffice
# (headless: Writer and Impress without the GUI). The fonts give those PDFs text to extract.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libreoffice-writer-nogui libreoffice-impress-nogui \
       fonts-liberation2 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && libreoffice --version
COPY pyproject.toml README.md ./
COPY docs/THIRD_PARTY_NOTICES.md ./THIRD_PARTY_NOTICES.md
COPY licenses ./licenses
RUN python -c 'import tomllib,subprocess,sys; cfg=tomllib.load(open("pyproject.toml","rb")); deps=cfg["project"]["optional-dependencies"]; selected=("platform","postgres","langgraph-postgres","langgraph","deepagents","anthropic","openai","switchyard","mcp","nvidia","tensors","signals","retriever","sandbox"); subprocess.run([sys.executable,"-m","pip","install",*dict.fromkeys(d for name in selected for d in deps[name])],check=True)'
# read_documents chunks web pages and text with the tokenizer NeMo Retriever pins (PDFs need none). It is cached here
# so the tool needs no Hugging Face access at run time; a build that can't reach Hugging Face leaves the cache
# writable, and the first web page read fetches it.
ENV HF_HOME=/opt/huggingface
RUN (python -c 'from nemo_retriever.common.modality.txt.split import DEFAULT_TOKENIZER_MODEL_ID as m; from nemo_retriever.common.modality.txt.tokenizer_provider import load_chunk_tokenizer; load_chunk_tokenizer(m)' \
     || echo "NeMo Retriever's tokenizer isn't cached: read_documents fetches it at run time") \
    && mkdir -p "$HF_HOME" && chmod -R a+rwX "$HF_HOME"
COPY src ./src
RUN pip install --no-deps .
# The commit this image was built from (CI's build-arg): LangSmith records it on every trace as revision_id, so a
# run ties to the harness that served it. Last, so a new commit rebuilds no dependency layer.
ARG REVISION=unknown
ENV LANGSMITH_REVISION_ID=${REVISION}
USER 10001:10001
