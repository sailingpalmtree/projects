FROM ubuntu:24.04 AS base
ENV DEBIAN_FRONTEND=noninteractive PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends python3 ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 20000 fieldwork \
    && useradd --uid 10001 --gid 20000 --no-create-home fieldwork
WORKDIR /opt/fieldwork

FROM base AS web
COPY . /opt/fieldwork/acadia_trail_lab/
USER 10001:20000
EXPOSE 8080
CMD ["python3", "-m", "acadia_trail_lab", "--host", "0.0.0.0", "--data", "/data", "--jobs", "/jobs"]

FROM base AS runner
RUN apt-get update && apt-get install -y --no-install-recommends g++ \
    && rm -rf /var/lib/apt/lists/*
COPY __init__.py curriculum.py runner.py /opt/fieldwork/acadia_trail_lab/
ENV FIELDWORK_RUNNER_CONTAINER=1
USER 0:20000
CMD ["python3", "-m", "acadia_trail_lab.runner", "--jobs", "/jobs"]
