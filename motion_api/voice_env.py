"""Voice settings shared by the API and the host-side Compose config check."""
import json
import math
import os
import sys
if __package__:
    from .env_values import TRUE_VALUES, FALSE_VALUES, validate_http_url
else:  # Also executed directly by Makefile.
    from env_values import TRUE_VALUES, FALSE_VALUES, validate_http_url


def read_voice_env(env=None):
    """Return constructor kwargs, or None when voice is disabled."""
    env = os.environ if env is None else env

    def value(key, default=''):
        v = env.get(key)
        return default if v is None or not str(v).strip() else str(v).strip()

    def boolean(key, default):
        v = value(key, '1' if default else '0').lower()
        if v in TRUE_VALUES:
            return True
        if v in FALSE_VALUES:
            return False
        raise ValueError(f'{key}: expected a boolean')

    def number(key, default, cast, minimum, maximum=None):
        try:
            v = cast(value(key, str(default)))
            if not math.isfinite(v) or v < minimum or (maximum is not None and v > maximum):
                raise ValueError
            return v
        except (ValueError, OverflowError):
            raise ValueError(f'{key}: invalid numeric value') from None

    if not boolean('VOICE_ENABLED', False):
        return None

    def endpoint(prefix, default_model):
        url_key = prefix + '_BASE_URL'
        url = value(url_key)
        try:
            validate_http_url(url)
        except ValueError:
            raise ValueError(f'{url_key}: expected an HTTP(S) base URL') from None
        return dict(base_url=url.rstrip('/'), api_key=env.get(prefix + '_API_KEY') or '',
                    model=value(prefix + '_MODEL', default_model),
                    timeout=number(prefix + '_TIMEOUT', 60, float, 0.001),
                    retries=number(prefix + '_RETRIES', 2, int, 0, 5))

    asr = endpoint('ASR', 'whisper')
    asr['language'] = value('ASR_LANGUAGE', 'auto')
    llm = endpoint('LLM', 'gemma4')
    llm.update(reasoning_effort=value('LLM_REASONING_EFFORT') or None,
               command_only=boolean('LLM_COMMAND_ONLY', True),
               json_mode=boolean('LLM_JSON_MODE', False))
    return dict(asr=asr, llm=llm, motion={'duration': number('VOICE_DURATION', 4, float, 0.001, 60)})


if __name__ == '__main__':
    try:
        # Read resolved Compose config via stdin; never echo its secret values.
        data = json.load(sys.stdin)
        voice = read_voice_env(data['services']['motion-api'].get('environment', {}))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        # JSON parsing errors may include input context; only report our known validation errors.
        message = str(exc) if isinstance(exc, ValueError) and str(exc).startswith(('VOICE_', 'ASR_', 'LLM_')) else 'Unable to validate Compose voice configuration'
        print(message, file=sys.stderr)
        sys.exit(1)
    print('Voice-to-VRMA: configured (connectivity not checked)' if voice else 'Voice-to-VRMA: disabled')
