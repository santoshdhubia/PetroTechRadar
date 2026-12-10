FROM python:3.11-slim
COPY solutions/requirements.txt /tmp/requirements.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: -r /tmp/requirements.txt && python -m pip check && rm /tmp/requirements.txt
WORKDIR /work
USER 65534:65534
