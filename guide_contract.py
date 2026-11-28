class GuideError(Exception):
    def __init__(self, status, code, **details):
        super().__init__(code)
        self.status = status
        self.code = code
        self.details = details

    def as_dict(self):
        return {'code': self.code, **self.details}


def require_fields(value, fields, field='body'):
    if not isinstance(value, dict):
        raise GuideError(400, 'invalid_object', field=field)
    missing = sorted(set(fields) - value.keys())
    extra = sorted(value.keys() - set(fields))
    if missing or extra:
        raise GuideError(400, 'invalid_fields', field=field, missing=missing, extra=extra)
    return value


def require_list(value, field):
    if not isinstance(value, list):
        raise GuideError(400, 'invalid_array', field=field)
    return value


def require_name(value, field):
    if not isinstance(value, str) or not value.strip():
        raise GuideError(400, 'invalid_name', field=field)
    return value


def require_id(value, field):
    if type(value) is not int or not 0 < value <= 2**63 - 1:
        raise GuideError(400, 'invalid_id', field=field)
    return value
