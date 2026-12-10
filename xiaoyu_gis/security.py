from __future__ import annotations

import keyring


class CredentialStore:
    SERVICE = "XiaoYuGIS"

    def _backend(self):
        backend = keyring.get_keyring()
        if getattr(backend, "priority", 0) <= 0:
            raise RuntimeError("系统安全凭据存储不可用，密钥未保存。请配置 Windows 凭据管理器后重试。")
        return backend

    def set(self, reference, value):
        self._backend()
        keyring.set_password(self.SERVICE, reference, value)

    def get(self, reference):
        try:
            self._backend()
            return keyring.get_password(self.SERVICE, reference)
        except Exception:
            return None

    def delete(self, reference):
        self._backend()
        keyring.delete_password(self.SERVICE, reference)
