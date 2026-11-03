FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1

# 1. Install LLVM/Clang 14, development libraries, and kernel build essentials
RUN apt-get update && apt-get install -y --no-install-recommends \
    clang-14 \
    lld-14 \
    llvm-14 \
    llvm-14-dev \
    libclang-14-dev \
    bear \
    cmake \
    build-essential \
    bison \
    flex \
    libelf-dev \
    libssl-dev \
    libncurses-dev \
    bc \
    rsync \
    git \
    python3 \
    python3-pip \
    python3-dev \
    python3-venv \
    linux-libc-dev \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

# 2. Configure default clang / LLVM toolchain alternatives and binary symlinks
RUN update-alternatives --install /usr/bin/clang clang /usr/bin/clang-14 100 && \
    update-alternatives --install /usr/bin/clang++ clang++ /usr/bin/clang++-14 100 && \
    update-alternatives --install /usr/bin/lld lld /usr/bin/lld-14 100 && \
    update-alternatives --install /usr/bin/ld.lld ld.lld /usr/bin/ld.lld-14 100 && \
    update-alternatives --install /usr/bin/cc cc /usr/bin/clang 100 && \
    update-alternatives --install /usr/bin/c++ c++ /usr/bin/clang++ 100 && \
    for tool in llvm-nm llvm-ar llvm-as llvm-objcopy llvm-strip llvm-readelf; do \
        ln -sf "/usr/bin/${tool}-14" "/usr/bin/${tool}"; \
    done

# 3. Robust libclang.so linking across x86_64, aarch64, and LLVM internal directories
RUN ARCH="$(uname -m)" && \
    for path in \
        /usr/lib/llvm-14/lib/libclang.so.1 \
        /usr/lib/llvm-14/lib/libclang-14.so.1 \
        "/usr/lib/${ARCH}-linux-gnu/libclang-14.so.1"; do \
        if [ -f "$path" ]; then \
            ln -sf "$path" /usr/lib/libclang.so && \
            ln -sf "$path" /usr/lib/libclang-14.so && break; \
        fi; \
    done && ldconfig

# 4. Core Python dependencies pinned for compatibility
RUN pip3 install --no-cache-dir \
        "clang==14.*" \
        "z3-solver==4.12.2.0" \
        typing_extensions \
        streamlit

WORKDIR /workspace

# 5. Clone pinned benchmark codebases into the workspace
RUN git clone --depth 1 --branch v6.1 https://github.com/torvalds/linux.git /workspace/linux && \
    git clone --depth 1 --branch 7.2.4 https://github.com/redis/redis.git /workspace/redis && \
    git clone --depth 1 --branch curl-8_5_0 https://github.com/curl/curl.git /workspace/curl && \
    git clone --depth 1 --branch version-3.45.1 https://github.com/sqlite/sqlite.git /workspace/sqlite

# Expose Streamlit's default port
EXPOSE 8501

CMD ["/bin/bash"]