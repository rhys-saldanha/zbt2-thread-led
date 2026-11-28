ARG BUILD_FROM=ghcr.io/home-assistant/base-python:3.14-alpine3.23
FROM ${BUILD_FROM}

ARG BUILD_VERSION=0.1.1
RUN pip install --no-cache-dir \
    "zbt2-thread-led @ https://github.com/rhys-saldanha/zbt2-thread-led/archive/refs/tags/v${BUILD_VERSION}.tar.gz#subdirectory=proxy"

COPY run.sh /
RUN chmod a+x /run.sh
CMD ["/run.sh"]
