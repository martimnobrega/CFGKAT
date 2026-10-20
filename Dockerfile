FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1

# 1. Install LLVM/Clang 14, development libraries, and toolchain essentials
RUN apt-get update && apt-get install -y --no-install-recommends \
    clang-14 \
    libclang-14-dev \
    llvm-14 \
    llvm-14-dev \
    bear \
    cmake \
    build-essential \
    git \
    python3 \
    python3-pip \
    python3-dev \
    python3-venv \
    linux-libc-dev \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

# 2. Configure default clang / clang++ alternatives
RUN update-alternatives --install /usr/bin/clang clang /usr/bin/clang-14 100 && \
    update-alternatives --install /usr/bin/clang++ clang++ /usr/bin/clang++-14 100 && \
    update-alternatives --install /usr/bin/cc cc /usr/bin/clang 100 && \
    update-alternatives --install /usr/bin/c++ c++ /usr/bin/clang++ 100

# 3. Robust libclang.so linking across potential multiarch / LLVM locations
RUN for path in \
        /usr/lib/llvm-14/lib/libclang.so.1 \
        /usr/lib/llvm-14/lib/libclang-14.so.1 \
        /usr/lib/x86_64-linux-gnu/libclang-14.so.1; do \
        if [ -f "$path" ]; then \
            ln -sf "$path" /usr/lib/libclang.so && \
            ln -sf "$path" /usr/lib/libclang-14.so && break; \
        fi; \
    done && ldconfig

# 4. Core Python dependencies pinned for compatibility
# Installing clang python bindings matching LLVM 14, and z3-solver for CF-GKAT equivalence checking
RUN pip3 install --no-cache-dir --upgrade pip && \
    pip3 install --no-cache-dir \
        "clang==14.*" \
        "z3-solver>=4.12.0" \
        typing_extensions

WORKDIR /workspace

CMD ["/bin/bash"]