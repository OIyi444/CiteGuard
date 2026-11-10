"""Share email-format validation across existing account forms. / 为现有账号表单提供共用的 Email 格式检查。"""

import re


def is_valid_email(email: str) -> bool:
    local, _, domain = email.partition("@")
    labels = domain.split(".")
    return (0 < len(email) <= 255
            and bool(local)
            and not any(char.isspace() for char in local)
            and not local.startswith(".")
            and not local.endswith(".")
            and ".." not in local
            and len(labels) >= 2
            and bool(re.fullmatch(r"[A-Za-z]{2,63}", labels[-1]))
            and all(label and label[0] != "-" and label[-1] != "-"
                    and re.fullmatch(r"[A-Za-z0-9-]+", label)
                    for label in labels))
