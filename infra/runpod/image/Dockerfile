# syntax=docker/dockerfile:1
FROM ubuntu:24.04 AS agent-base
ARG BUILD_DATE=development
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    CASTDEN_MOUNT=/workspace CASTDEN_SCRATCH=/castden-scratch \
    CASTDEN_IMAGE_VERSION=${BUILD_DATE}
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.12 python-is-python3 ca-certificates tini \
 && rm -rf /var/lib/apt/lists/*
# Container-local scratch on the instance's own disk. ComfyUI's temp directory
# lives here rather than on the billed network volume: it holds intermediates
# for one generation and is meant to die with the instance.
RUN mkdir -p /castden-scratch && chmod 700 /castden-scratch
EXPOSE 19124
WORKDIR /opt/castden
ENTRYPOINT ["/usr/bin/tini", "-s", "--", "/opt/castden/start.sh"]

FROM agent-base AS download
ENV CASTDEN_ROLE=download
COPY seeds/ /opt/castden/seeds/
COPY podagent.py model_install.py start.sh /opt/castden/
COPY castden-lease /usr/local/bin/castden-lease
RUN chmod 755 /opt/castden/start.sh /usr/local/bin/castden-lease

FROM ubuntu:24.04 AS builder

ARG COMFYUI_VERSION=v0.33.1
ARG LOGIN_NODE_SHA=5fce3036f440bddfa2a00a6cba4855766fafb644
ARG KREA2_EDIT_SHA=7756566160c4a1b24bb1bd9f0ff3ced1a83d7547
ARG KJNODES_SHA=3f20054214fec9f9234fd3841ae6f1e4287948f6
ARG TORCH_VERSION=2.10.0+cu128
ARG TORCHVISION_VERSION=0.25.0+cu128
ARG TORCHAUDIO_VERSION=2.10.0+cu128
ARG TORCH_INDEX_SUFFIX=cu128

ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 PIP_ROOT_USER_ACTION=ignore

RUN apt-get update && apt-get install -y --no-install-recommends \
      python3.12 python3.12-venv python3.12-dev \
      build-essential ca-certificates curl git \
 && rm -rf /var/lib/apt/lists/*

RUN python3.12 -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
RUN pip install --upgrade pip setuptools wheel

RUN mkdir -p /ComfyUI \
 && curl -fsSL "https://github.com/comfyanonymous/ComfyUI/archive/refs/tags/${COMFYUI_VERSION}.tar.gz" \
    | tar -xz --strip-components=1 -C /ComfyUI

RUN mkdir -p /ComfyUI/custom_nodes/ComfyUI-Login \
 && curl -fsSL "https://github.com/liusida/ComfyUI-Login/archive/${LOGIN_NODE_SHA}.tar.gz" \
    | tar -xz --strip-components=1 -C /ComfyUI/custom_nodes/ComfyUI-Login

RUN mkdir -p /ComfyUI/custom_nodes/ComfyUI-Krea2-Ostris-Edit \
 && curl -fsSL "https://github.com/ostris/ComfyUI-Krea2-Ostris-Edit/archive/${KREA2_EDIT_SHA}.tar.gz" \
    | tar -xz --strip-components=1 -C /ComfyUI/custom_nodes/ComfyUI-Krea2-Ostris-Edit

RUN mkdir -p /ComfyUI/custom_nodes/ComfyUI-KJNodes \
 && curl -fsSL "https://github.com/kijai/ComfyUI-KJNodes/archive/${KJNODES_SHA}.tar.gz" \
    | tar -xz --strip-components=1 -C /ComfyUI/custom_nodes/ComfyUI-KJNodes

RUN pip install \
      --index-url "https://download.pytorch.org/whl/${TORCH_INDEX_SUFFIX}" \
      "torch==${TORCH_VERSION}" \
      "torchvision==${TORCHVISION_VERSION}" \
      "torchaudio==${TORCHAUDIO_VERSION}"

RUN printf 'torch==%s\ntorchvision==%s\ntorchaudio==%s\n' \
      "${TORCH_VERSION}" "${TORCHVISION_VERSION}" "${TORCHAUDIO_VERSION}" \
      > /tmp/constraints.txt \
 && pip install -c /tmp/constraints.txt -r /ComfyUI/requirements.txt \
 && pip install -c /tmp/constraints.txt -r /ComfyUI/custom_nodes/ComfyUI-Login/requirements.txt \
 && pip install -c /tmp/constraints.txt -r /ComfyUI/custom_nodes/ComfyUI-KJNodes/requirements.txt \
 && rm -f /tmp/constraints.txt

# comfyui-workflow-templates (pinned via /ComfyUI/requirements.txt) unconditionally
# pulls in separately-versioned image/video/api/other/assets-01 bundles (~400 MB
# uncompressed) purely to back ComfyUI's bundled template *browser*. Castden
# renders its own workflow graphs and never serves that browser, so the bundles
# are dead weight -- only the small manifest/core/json packages stay, since
# those are what ComfyUI actually imports. Each bundled asset is resolved lazily
# through importlib.resources (comfyui_workflow_templates_core/loader.py), and
# on the first missing bundle app/frontend_management.py's template_asset_map()
# catches the FileNotFoundError and returns None -- ComfyUI then simply never
# registers the /templates route instead of raising, so this is safe at startup.
RUN rm -rf /opt/venv/lib/python3.12/site-packages/comfyui_workflow_templates_media_*

# triton (~641 MB) arrives only because torch declares it unconditionally on Linux.
# It backs torch.compile, which this image never enables: podagent builds the ComfyUI
# argv without --enable-triton-backend, so comfy/quant_ops.py's sole `import triton`
# sits behind a flag that is never set. The only other consumers are KJNodes'
# PatchTritonVAE node and its LTX2 fused kernels, both of which degrade gracefully
# (nodes/ltxv_nodes.py gates every kernel on HAS_TRITON; __init__.py wraps the
# PatchTritonVAE import in try/except). None of the eleven node classes the RPG
# recipes require touches it -- packages/rpg/requirements.json lists ten ComfyUI core
# nodes plus Krea2PromptWeight, and the Krea2 node tree has no triton reference.
# Verified by running this image with triton deleted: torch 2.10.0+cu128 and
# comfy.cli_args both import cleanly.
RUN rm -rf /opt/venv/lib/python3.12/site-packages/triton /opt/venv/lib/python3.12/site-packages/triton-*

RUN cd /ComfyUI && python -c "\
import os, sys; \
from comfy.cli_args import parser; \
WL = ['ComfyUI-Login', 'ComfyUI-Krea2-Ostris-Edit', 'ComfyUI-KJNodes', 'websocket_image_save.py']; \
a = parser.parse_args(['--disable-all-custom-nodes', '--whitelist-custom-nodes'] + WL); \
assert a.disable_all_custom_nodes is True, 'disable-all-custom-nodes did not set its flag'; \
assert list(a.whitelist_custom_nodes) == WL, f'whitelist parsed as {a.whitelist_custom_nodes}'; \
present = set(os.listdir('custom_nodes')); \
missing = [w for w in WL if w not in present]; \
sys.exit(f'whitelisted but not present in custom_nodes: {missing} -- have {sorted(present)}') if missing else None; \
print('cli flags and whitelist OK on ComfyUI', open('comfyui_version.py').read().strip().split()[-1])"

RUN python -m compileall -q /ComfyUI /opt/venv/lib

FROM agent-base AS renderer
ARG COMFYUI_VERSION=v0.33.1
ARG LOGIN_NODE_SHA=5fce3036f440bddfa2a00a6cba4855766fafb644
ARG KREA2_EDIT_SHA=7756566160c4a1b24bb1bd9f0ff3ced1a83d7547
ARG KJNODES_SHA=3f20054214fec9f9234fd3841ae6f1e4287948f6
ARG TORCH_VERSION=2.10.0+cu128
ENV PATH=/opt/venv/bin:$PATH CASTDEN_ROLE=renderer \
    NVIDIA_VISIBLE_DEVICES=all NVIDIA_DRIVER_CAPABILITIES=all \
    CASTDEN_COMFYUI_VERSION=${COMFYUI_VERSION} CASTDEN_TORCH_VERSION=${TORCH_VERSION} \
    CASTDEN_LOGIN_NODE_SHA=${LOGIN_NODE_SHA} CASTDEN_KREA2_EDIT_SHA=${KREA2_EDIT_SHA} \
    CASTDEN_KJNODES_SHA=${KJNODES_SHA}
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg libgomp1 libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /ComfyUI /ComfyUI
COPY extra_model_paths.yaml /ComfyUI/extra_model_paths.yaml
EXPOSE 8188
WORKDIR /ComfyUI
COPY podagent.py model_install.py start.sh /opt/castden/
COPY castden-lease /usr/local/bin/castden-lease
RUN chmod 755 /opt/castden/start.sh /usr/local/bin/castden-lease
