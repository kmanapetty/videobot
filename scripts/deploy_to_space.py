"""Copies this app to a Hugging Face Space. Run by GitHub Actions after each merge.

Needs these environment variables (set as GitHub repository secrets):
  HF_TOKEN        Hugging Face token with "write" access (also used by the app for pictures)
  GEMINI_API_KEY  Google Gemini key (copied into the Space as a secret)
  HF_SPACE        Optional. The Space name, like "your-username/videobot".
                  Defaults to <your Hugging Face username>/videobot.
"""
import os
import sys

from huggingface_hub import HfApi

token = os.environ.get("HF_TOKEN", "").strip()
if not token:
    print("HF_TOKEN secret is not set in GitHub, so nothing was deployed. See the README.")
    sys.exit(0)

api = HfApi(token=token)
space = os.environ.get("HF_SPACE", "").strip() or f"{api.whoami()['name']}/videobot"
print(f"Deploying to https://huggingface.co/spaces/{space}")

# Make the Space if it doesn't exist yet. New Spaces are private (only you can open them).
api.create_repo(space, repo_type="space", space_sdk="gradio", private=True, exist_ok=True)

# Keep the Space's secrets in step with the GitHub secrets.
for name in ("GEMINI_API_KEY", "HF_TOKEN"):
    value = os.environ.get(name, "").strip()
    if value:
        api.add_space_secret(space, name, value)
        print(f"Updated Space secret {name}")

api.upload_folder(
    repo_id=space,
    repo_type="space",
    folder_path=".",
    ignore_patterns=[".git/*", ".github/*", "scripts/*", ".env", "output/*", ".venv/*", "**/__pycache__/*"],
    delete_patterns=["*.py", "videobot/*", "fonts/*", "requirements.txt", "README.md"],
    commit_message=f"Deploy from GitHub {os.environ.get('GITHUB_SHA', '')[:7]}",
)
print(f"Done. Open https://huggingface.co/spaces/{space}")
