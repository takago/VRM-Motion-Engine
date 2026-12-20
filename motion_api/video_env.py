"""Video settings, shared by the host-side Compose check and gateway."""
import json
import os
import sys
if __package__:
    from .env_values import TRUE_VALUES, FALSE_VALUES, validate_http_url
else:  # Also executed directly by Makefile.
    from env_values import TRUE_VALUES, FALSE_VALUES, validate_http_url

DEFAULT_URL = "http://video-to-vrma:28004"


def _video_config(env=None):
    """Resolve URL and explicit enablement together."""
    env = os.environ if env is None else env
    flag = str(env.get("VIDEO_ENABLED", "") if env.get("VIDEO_ENABLED") is not None else "").strip().lower()
    url = str(env.get("VIDEO_TO_VRMA_URL") or "").strip().rstrip("/")
    if flag in FALSE_VALUES:
        return "", False
    enabled = flag in TRUE_VALUES
    if enabled:
        url = url or DEFAULT_URL
    elif flag:
        raise ValueError("VIDEO_ENABLED: expected a boolean")
    if url:
        try:
            validate_http_url(url)
        except ValueError:
            raise ValueError("VIDEO_TO_VRMA_URL: expected an HTTP(S) base URL") from None
    return url, enabled


def read_video_env(env=None):
    """Explicit flag wins; older .env files retain URL-only behavior."""
    return _video_config(env)[0]


def local_profile(env):
    """Only explicit enablement requests an extra local container on make up.

    Legacy URL-only deployments may use an external or already running service.
    Explicit up-capture/up-all always start the local container.
    """
    url, enabled = _video_config(env)
    return enabled and url == DEFAULT_URL


if __name__ == "__main__":
    try:
        data = json.load(sys.stdin)
        env = data["services"]["motion-api"].get("environment", {})
        if sys.argv[1:] == ["--require-local"]:
            if read_video_env(env) != DEFAULT_URL:
                raise ValueError("VIDEO_TO_VRMA_URL: local capture requires http://video-to-vrma:28004; use make up with VIDEO_ENABLED=1 for an external server")
            print("Video-to-VRMA: local capture configured")
        elif sys.argv[1:] == ["--profile"]:
            print("--profile capture" if local_profile(env) else "")
        else:
            print("Video-to-VRMA: configured (connectivity not checked)" if read_video_env(env) else "Video-to-VRMA: disabled")
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        message = str(exc) if isinstance(exc, ValueError) and str(exc).startswith(("VIDEO_ENABLED:", "VIDEO_TO_VRMA_URL:")) else "Unable to validate Compose video configuration"
        print(message, file=sys.stderr)
        sys.exit(1)
