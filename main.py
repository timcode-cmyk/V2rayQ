import sys
import json
import subprocess
import base64
import socket
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote
from urllib.request import urlopen
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QTextEdit, QListWidget,
                               QMessageBox)
from PySide6.QtCore import Qt


class V2RayManager(QWidget):
    def __init__(self):
        super().__init__()
        self.config_path = Path("/opt/homebrew/etc/v2ray/config.json")
        self.account_path = Path.home() / ".v2rayq_accounts.json"
        self.accounts = []
        self.init_ui()
        self.load_accounts()

    def init_ui(self):
        self.setWindowTitle("V2Ray 节点管理器 (macOS)")
        self.setMinimumWidth(640)

        layout = QVBoxLayout()

        parser_layout = QHBoxLayout()
        self.vless_link_input = QLineEdit()
        self.vless_link_input.setPlaceholderText("填入 VLESS 链接，例如 vless://... 或 vmess://...")
        parser_layout.addWidget(self.vless_link_input)

        self.add_link_btn = QPushButton("添加节点")
        self.add_link_btn.clicked.connect(self.on_add_link)
        parser_layout.addWidget(self.add_link_btn)

        layout.addLayout(parser_layout)

        subs_layout = QHBoxLayout()
        self.sub_url_input = QLineEdit()
        self.sub_url_input.setPlaceholderText("订阅链接，例如 https://... (base64 或 plain) ")
        subs_layout.addWidget(self.sub_url_input)

        self.import_sub_btn = QPushButton("导入订阅")
        self.import_sub_btn.clicked.connect(self.on_import_subscription)
        subs_layout.addWidget(self.import_sub_btn)

        layout.addLayout(subs_layout)

        self.refresh_status_btn = QPushButton("刷新节点状态")
        self.refresh_status_btn.clicked.connect(self.refresh_status)
        layout.addWidget(self.refresh_status_btn)

        self.account_list = QListWidget()
        self.account_list.itemSelectionChanged.connect(self.on_account_selected)
        layout.addWidget(QLabel("账号列表 (双击选中或刷新状态)"))
        layout.addWidget(self.account_list)

        detail_layout = QVBoxLayout()
        self.addr_input = QLineEdit()
        self.uuid_input = QLineEdit()
        detail_layout.addWidget(QLabel("选中节点地址:"))
        detail_layout.addWidget(self.addr_input)
        detail_layout.addWidget(QLabel("选中节点 UUID:"))
        detail_layout.addWidget(self.uuid_input)

        btn_layout = QHBoxLayout()
        self.apply_btn = QPushButton("写入配置并重启 V2Ray")
        self.apply_btn.clicked.connect(self.apply_config)
        self.delete_btn = QPushButton("删除选中节点")
        self.delete_btn.clicked.connect(self.delete_selected_account)

        btn_layout.addWidget(self.apply_btn)
        btn_layout.addWidget(self.delete_btn)
        detail_layout.addLayout(btn_layout)

        layout.addLayout(detail_layout)

        self.log_area = QTextEdit()
        self.log_area.setReadOnly(True)
        self.log_area.setStyleSheet("background-color: #1e1e1e; color: #00ff00; font-family: monospace;")
        layout.addWidget(QLabel("系统日志:"))
        layout.addWidget(self.log_area)

        self.setLayout(layout)

    def log(self, msg):
        self.log_area.append(msg)

    def load_accounts(self):
        if self.account_path.exists():
            try:
                self.accounts = json.loads(self.account_path.read_text(encoding="utf-8"))
            except Exception as e:
                self.log(f"加载账号文件失败: {e}")
                self.accounts = []
        else:
            self.accounts = []
        self.update_account_list()

    def save_accounts(self):
        try:
            self.account_path.write_text(json.dumps(self.accounts, ensure_ascii=False, indent=2), encoding="utf-8")
            self.log(f"已保存 {len(self.accounts)} 个节点到 {self.account_path}")
        except Exception as e:
            self.log(f"保存账号失败: {e}")

    def update_account_list(self):
        self.account_list.clear()
        for i, node in enumerate(self.accounts):
            name = node.get("remark") or f"{node.get('address')}:{node.get('port') or ''}"
            status = node.get("status", "未知")
            self.account_list.addItem(f"[{status}] {name}")

    def on_account_selected(self):
        selected = self.account_list.currentRow()
        if selected < 0 or selected >= len(self.accounts):
            return
        node = self.accounts[selected]
        self.addr_input.setText(node.get("address", ""))
        self.uuid_input.setText(node.get("id", ""))

    def delete_selected_account(self):
        idx = self.account_list.currentRow()
        if idx < 0 or idx >= len(self.accounts):
            QMessageBox.information(self, "提示", "请先选择一个节点")
            return
        del self.accounts[idx]
        self.save_accounts()
        self.update_account_list()

    def parse_vless_link(self, link):
        try:
            link = link.strip()
            if link.startswith("vless://") or link.startswith("vmess://"):
                parsed = urlparse(link)
                scheme = parsed.scheme
                if scheme == "vless":
                    uid = parsed.username or parsed.netloc.split("@")[0] if "@" in parsed.netloc else ""
                    address = parsed.hostname
                    port = parsed.port or 443
                    params = parse_qs(parsed.query)
                    path = params.get("path", ["/"])[0]
                    security = params.get("security", ["tls"])[0]
                    network = params.get("type", ["ws"])[0]
                    remark = unquote(parsed.fragment) if parsed.fragment else ""
                    return {
                        "type": "vless",
                        "address": address,
                        "port": port,
                        "id": uid,
                        "security": security,
                        "network": network,
                        "path": path,
                        "remark": remark,
                        "status": "未知",
                    }
                else:
                    # vmess base64 decode
                    raw = base64.urlsafe_b64decode(parsed.netloc + "===").decode("utf-8") if parsed.netloc else base64.urlsafe_b64decode(link[8:] + "===").decode("utf-8")
                    obj = json.loads(raw)
                    return {
                        "type": "vmess",
                        "address": obj.get("add"),
                        "port": int(obj.get("port", 0)),
                        "id": obj.get("id"),
                        "security": obj.get("tls", ""),
                        "network": obj.get("net", ""),
                        "path": obj.get("path", ""),
                        "remark": obj.get("ps", ""),
                        "status": "未知",
                    }
            elif link.startswith("ss://"):
                # 暂不支持 ss
                return None
        except Exception as e:
            self.log(f"解析链接失败: {e}")
            return None

    def on_add_link(self):
        link = self.vless_link_input.text().strip()
        if not link:
            QMessageBox.warning(self, "错误", "请输入 VLESS / VMESS 链接")
            return
        node = self.parse_vless_link(link)
        if not node:
            QMessageBox.warning(self, "错误", "无法解析链接，请检查格式")
            return
        self.accounts.append(node)
        self.save_accounts()
        self.update_account_list()
        self.refresh_status()

    def on_import_subscription(self):
        url = self.sub_url_input.text().strip()
        if not url:
            QMessageBox.warning(self, "错误", "请输入订阅链接")
            return
        try:
            self.log(f"开始下载订阅: {url}")
            content = urlopen(url, timeout=10).read().decode("utf-8", errors="ignore")
            # 判断是否 base64 内容
            try:
                decoded = base64.b64decode(content).decode("utf-8", errors="ignore")
                if "vless://" in decoded or "vmess://" in decoded:
                    content = decoded
            except Exception:
                pass

            for line in content.strip().splitlines():
                line = line.strip()
                if not line:
                    continue
                if line.startswith("#"):
                    continue
                try:
                    if not (line.startswith("vless://") or line.startswith("vmess://")):
                        # 订阅有时候被做成 base64、这一层再 decode
                        decoded = base64.b64decode(line + "===").decode("utf-8", errors="ignore")
                        line = decoded.strip()
                    node = self.parse_vless_link(line)
                    if node:
                        self.accounts.append(node)
                except Exception:
                    continue

            self.save_accounts()
            self.update_account_list()
            self.refresh_status()
            self.log("订阅导入完成")
        except Exception as e:
            QMessageBox.warning(self, "错误", f"订阅导入失败: {e}")

    def check_node_status(self, node):
        addr = node.get("address")
        port = int(node.get("port") or 0)
        if not addr or not port:
            return "无效"
        try:
            with socket.create_connection((addr, port), timeout=4):
                return "可达"
        except Exception:
            return "不可达"

    def refresh_status(self):
        if not self.accounts:
            self.log("没有账号，无需刷新")
            return
        self.log("开始刷新节点状态...")
        for node in self.accounts:
            node["status"] = self.check_node_status(node)
        self.update_account_list()
        self.save_accounts()
        self.log("节点状态刷新完成")

    def generate_config_from_node(self, node):
        if not node or node.get("type") != "vless":
            return None
        addr = node.get("address")
        port = int(node.get("port") or 443)
        uuid = node.get("id")

        return {
            "log": {"loglevel": "warning"},
            "inbounds": [{"port": 1080, "protocol": "socks", "settings": {"auth": "noauth", "udp": True}}],
            "outbounds": [{
                "protocol": "vless",
                "settings": {"vnext": [{"address": addr, "port": port, "users": [{"id": uuid, "encryption": "none"}]}]},
                "streamSettings": {
                    "network": node.get("network", "ws"),
                    "security": node.get("security", "tls"),
                    "tlsSettings": {"serverName": node.get("address")},
                    "wsSettings": {"path": node.get("path", "/")}
                },
                "tag": "proxy"
            }, {"protocol": "freedom", "tag": "direct"}],
            "routing": {"rules": [{"type": "field", "ip": ["geoip:private"], "outboundTag": "direct"}]}
        }

    def apply_config(self):
        idx = self.account_list.currentRow()
        if idx < 0 or idx >= len(self.accounts):
            QMessageBox.warning(self, "错误", "请先选择一个要写入的节点")
            return
        node = self.accounts[idx]
        config_data = self.generate_config_from_node(node)
        if not config_data:
            QMessageBox.warning(self, "错误", "仅支持 VLESS 节点写入配置")
            return

        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            self.config_path.write_text(json.dumps(config_data, indent=2, ensure_ascii=False), encoding="utf-8")
            self.log(f"已写入 V2Ray 配置: {self.config_path}")

            result = subprocess.run(["brew", "services", "restart", "v2ray"], capture_output=True, text=True)
            if result.returncode == 0:
                self.log("✅ V2Ray 服务已重启！ 127.0.0.1:1080 (SOCKS5)")
            else:
                self.log(f"❌ 重启失败: {result.stderr}")

        except Exception as e:
            self.log(f"配置写入失败: {e}")

    def stop_service(self):
        subprocess.run(["brew", "services", "stop", "v2ray"])
        self.log("🛑 服务已停止")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = V2RayManager()
    window.show()
    sys.exit(app.exec())