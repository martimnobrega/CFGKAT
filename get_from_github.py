import subprocess
import sys

def get_github_repo(github_url, output_dir):
    try:
        subprocess.run(["git", "clone", "--depth", "1", github_url, output_dir], check=True)
        print(f"Repository cloned successfully to '{output_dir}'.")
    except subprocess.CalledProcessError as e:
        print(f"Error cloning repository: {e}")

if __name__ == "__main__":
    #linux: https://github.com/torvalds/linux.git
    #redis: https://github.com/redis/redis.git
    #SQLite: https://github.com/sqlite/sqlite.git
    #Curl: https://github.com/curl/curl.git
    if len(sys.argv) == 3:
        github_repo = sys.argv[1]
        output_dir = sys.argv[2]
        get_github_repo(github_repo, output_dir)
    else:
        print("Usage: python get_from_github.py <github_url_or_local_dir> [output_dir]")
