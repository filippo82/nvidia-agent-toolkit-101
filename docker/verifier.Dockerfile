FROM python:3.14-slim-bookworm
COPY docker/verifier_runner.py /runner.py
USER 65534:65534
ENTRYPOINT ["timeout", "25", "python", "-I", "-B", "/runner.py"]
