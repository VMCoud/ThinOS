"""Security settings share the admin configuration draft and its revision."""
from PySide6.QtWidgets import QCheckBox, QGridLayout, QWidget
from device_policy import SECURITY_LABELS, security
from visual import label


class Security(QWidget):
    def __init__(self, draft):
        super().__init__()
        self.draft = draft
        self.boxes = {}
        layout = QGridLayout(self)
        layout.addWidget(label("终端安全策略", "section"), 0, 0, 1, 2)
        current = security(draft)
        for i, (key, title) in enumerate(SECURITY_LABELS.items()):
            box = self.boxes[key] = QCheckBox(title)
            box.setChecked(current[key])
            box.toggled.connect(self.changed)
            layout.addWidget(box, 1 + i // 2, i % 2)
        hint = label("管理员保存配置后生效。USB 存储映射需同时允许存储和文件传输。撤回会话使用的权限会断开对应连接。", "muted")
        hint.setWordWrap(True)
        layout.addWidget(hint, layout.rowCount(), 0, 1, 2)

    def changed(self):
        self.draft["securityPolicy"] = {k: box.isChecked() for k, box in self.boxes.items()}
