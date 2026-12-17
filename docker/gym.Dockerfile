FROM ghcr.io/astral-sh/uv:0.13.8 AS uv
# Gym's Hydra CLI is not compatible with Python 3.14 argparse validation.
# Keep its interpreter separate from the Python 3.14 Hermes source runtime.
FROM python:3.13-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*
ARG GYM_REPOSITORY
ARG GYM_REF
RUN git init /opt/gym && cd /opt/gym \
    && git remote add origin "$GYM_REPOSITORY" \
    && git fetch --depth 1 origin "$GYM_REF" && git checkout --detach FETCH_HEAD \
    && test "$(git rev-parse HEAD)" = "$GYM_REF" \
    && uv pip install --system -e .
WORKDIR /stack
COPY pyproject.toml uv.lock ./
COPY docker/gym_resources /opt/gym/resources_servers/toolkit_eval
COPY src ./src
RUN uv pip install --system .
ENV PYTHONPATH=/opt/gym
WORKDIR /opt/gym
RUN python -c 'import yaml; from agent_stack.evaluation import gym_config; print(yaml.safe_dump(gym_config("http://127.0.0.1:1",180)))' > /tmp/gym-prefetch.yaml \
    && gym env prefetch --config /tmp/gym-prefetch.yaml \
    && python -c 'import yaml; from agent_stack.campaign import campaign_config; print(yaml.safe_dump(campaign_config("http://127.0.0.1:1",180,"/tmp")))' > /tmp/campaign-prefetch.yaml \
    && gym env prefetch --config /tmp/campaign-prefetch.yaml
