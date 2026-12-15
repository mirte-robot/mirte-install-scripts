# Hides passwords in what provisioning prints, so they never end up in a log:
# every value of a key with 'password' in its name becomes ***.


def redact(value):
    if isinstance(value, dict):
        return {
            key: "***" if "password" in str(key) and value[key] else redact(value[key])
            for key in value
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value
