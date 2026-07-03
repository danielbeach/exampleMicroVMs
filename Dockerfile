# syntax=docker/dockerfile:1
#
# Application container for the Lambda MicroVM. Lambda runs this Dockerfile on top of
# its managed MicroVM base image (--base-image-arn), starts the app via CMD, waits for
# the /ready hook, then snapshots the running process.
#
# Runs the same locally: `docker build -t dump-processor . && docker run -p 8080:8080 ...`
FROM public.ecr.aws/lambda/microvms:al2023-minimal

WORKDIR /app

# The al2023-minimal base is stripped and ships no Python. Its default python3 is 3.9,
# but the app uses 3.10+ union syntax (`str | None`) that pydantic evals at import — so
# install 3.11 explicitly and use it for both pip and the CMD.
RUN dnf install -y python3.11 python3.11-pip && dnf clean all
COPY requirements.txt .
RUN python3.11 -m pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY sample_data/ ./sample_data/

# The app listens here; Lambda ingress connectors route HTTPS to this port.
EXPOSE 8080

# Lambda snapshots the running state started by this command.
CMD ["python3.11", "-m", "uvicorn", "app.server:app", "--host", "0.0.0.0", "--port", "8080"]
