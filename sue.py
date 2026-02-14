"""
SUE Terminal v5.0 - Plugin Extension System with Enhanced UX
Features: Plugin architecture, improved input UX, better API error handling
"""
from __future__ import annotations
import os, sys, json, time, random, traceback, re, logging, pickle, socket
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Tuple, Callable
from pathlib import Path
from datetime import datetime
from collections import defaultdict, Counter
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.text import Text
from rich.align import Align

try:
    import pdfplumber
    PDF_SUPPORT = True
except:
    PDF_SUPPORT = False

try:
    import pyperclip
    CLIPBOARD_SUPPORT = True
except:
    CLIPBOARD_SUPPORT = False

# Config
BASE_DIR = Path.home() / ".sue_terminal"
BASE_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
MEMORY_DIR = BASE_DIR / "memories"
MEMORY_DIR.mkdir(parents=True, exist_ok=True)
PDF_DIR = Path.home() / "Documents" / "pdfs"
PDF_DIR.mkdir(parents=True, exist_ok=True)
ML_DIR = BASE_DIR / "ml_models"
ML_DIR.mkdir(parents=True, exist_ok=True)
PLUGIN_DIR = BASE_DIR / "plugins"
PLUGIN_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s', handlers=[logging.FileHandler(LOG_DIR / f"sue_{datetime.now().strftime('%Y%m%d')}.log"), logging.StreamHandler()])
logger = logging.getLogger("SUE")

@dataclass
class Config:
    llama_base_url: str = "http://127.0.0.1:8080"
    llama_model: str = "local"
    openai_api_key: str = ""  # Set your key here or via environment
    openai_model: str = "gpt-4"
    openai_base_url: str = "https://api.openai.com/v1"
    active_backend: str = "auto"
    moltbook_api_key: str = ""  # Set if using Moltbook
    moltbook_base_url: str = "https://api.moltbook.com/v1"
    llm_timeout: int = 120
    llm_temp: float = 0.7
    llm_max_tokens: int = 2048
    enable_rain: bool = True
    rain_density: float = 0.12
    history_turns: int = 20
    request_timeout: int = 10
    enable_ml: bool = True
    offline_mode: bool = False

    def __post_init__(self):
        """Validate configuration on startup"""
        if self.openai_api_key and not self.openai_api_key.startswith('sk-'):
            logger.warning("⚠️  OpenAI API key format appears invalid")
        if not self.openai_api_key:
            logger.info("ℹ️  No OpenAI API key - will use local/offline mode")

config = Config()
console = Console()

# DNS & Network Diagnostics
class NetworkDiagnostics:
    """DNS and network connectivity diagnostics"""

    @staticmethod
    def resolve_hostname(hostname: str, timeout: float = 3.0) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Try to resolve hostname to IP
        Returns: (success, ip_address, error_message)
        """
        try:
            socket.setdefaulttimeout(timeout)
            ip = socket.gethostbyname(hostname)
            return True, ip, None
        except socket.gaierror as e:
            return False, None, f"DNS resolution failed: {e}"
        except socket.timeout:
            return False, None, "DNS lookup timed out"
        except Exception as e:
            return False, None, f"Network error: {e}"

    @staticmethod
    def test_connectivity(url: str, timeout: float = 5.0) -> Tuple[bool, Optional[str]]:
        """
        Test if URL is reachable
        Returns: (success, error_message)
        """
        try:
            response = requests.head(url, timeout=timeout, allow_redirects=True)
            return True, None
        except requests.exceptions.ConnectionError as e:
            return False, f"Connection failed: {e}"
        except requests.exceptions.Timeout:
            return False, "Connection timed out"
        except Exception as e:
            return False, f"Error: {e}"

    @staticmethod
    def diagnose_all() -> Dict[str, Any]:
        """Run full diagnostic check"""
        results = {
            "timestamp": datetime.now().isoformat(),
            "dns_tests": {},
            "connectivity_tests": {},
            "recommendations": []
        }

        # Test DNS resolution
        hostnames = [
            ("api.openai.com", "OpenAI API"),
            ("api.moltbook.com", "Moltbook API"),
            ("8.8.8.8", "Google DNS"),
            ("1.1.1.1", "Cloudflare DNS")
        ]

        for hostname, name in hostnames:
            success, ip, error = NetworkDiagnostics.resolve_hostname(hostname)
            results["dns_tests"][name] = {
                "hostname": hostname,
                "success": success,
                "ip": ip,
                "error": error
            }

        # Test connectivity
        urls = [
            ("https://api.openai.com", "OpenAI API"),
            ("https://api.moltbook.com", "Moltbook API"),
            ("http://127.0.0.1:8080", "Local llama.cpp")
        ]

        for url, name in urls:
            success, error = NetworkDiagnostics.test_connectivity(url)
            results["connectivity_tests"][name] = {
                "url": url,
                "success": success,
                "error": error
            }

        # Generate recommendations
        dns_failures = sum(1 for test in results["dns_tests"].values() if not test["success"])
        if dns_failures > 0:
            results["recommendations"].append("DNS resolution issues detected")
            results["recommendations"].append("Check /etc/resolv.conf or DNS settings")
            results["recommendations"].append("Try: sudo systemctl restart NetworkManager")

        conn_failures = sum(1 for test in results["connectivity_tests"].values() if not test["success"])
        if conn_failures > 0:
            results["recommendations"].append("Connectivity issues detected")
            results["recommendations"].append("Check firewall settings")
            results["recommendations"].append("Enable offline mode: /offline on")

        return results

# Enhanced Error Handling
class SUEError(Exception):
    def __init__(self, message: str, error_code: str = "ERROR", context: Dict = None):
        self.message = message
        self.error_code = error_code
        self.context = context or {}
        self.timestamp = datetime.now().isoformat()
        super().__init__(self.message)
    def format_for_user(self) -> str:
        msg = f"[{self.error_code}] {self.message}"
        if self.context:
            msg += f"\n  Context: {json.dumps(self.context, indent=2)}"
        return msg

class NetworkError(SUEError):
    def __init__(self, message: str, context: Dict = None):
        super().__init__(message, "NETWORK", context)

class DNSError(SUEError):
    def __init__(self, message: str, context: Dict = None):
        super().__init__(message, "DNS", context)

class ErrorHandler:
    @staticmethod
    def handle(error: Exception, operation: str = "unknown") -> str:
        if isinstance(error, SUEError):
            logger.error(f"Error in {operation}: {error.format_for_user()}")
            return error.format_for_user()
        context = {"operation": operation, "type": type(error).__name__}
        logger.error(f"Error in {operation}: {str(error)}")

        # Special handling for DNS errors
        if "Name or service not known" in str(error) or "getaddrinfo failed" in str(error):
            return DNSError(
                "DNS resolution failed. Cannot resolve hostname to IP address.",
                {**context, "suggestion": "Run /diagnose to check DNS configuration"}
            ).format_for_user()

        if isinstance(error, requests.exceptions.ConnectionError):
            return NetworkError("Connection failed. Check network.", context).format_for_user()
        elif isinstance(error, requests.exceptions.Timeout):
            return NetworkError("Request timed out.", context).format_for_user()
        else:
            return SUEError(f"Error: {error}", "UNKNOWN", context).format_for_user()

# Security
class SecurityManager:
    def __init__(self):
        self.request_history = defaultdict(list)
    def validate_input(self, user_input: str) -> Tuple[bool, Optional[str]]:
        return True, None
    def rate_limit_check(self, identifier: str = "default") -> Tuple[bool, Optional[str]]:
        return True, None
    def sanitize_output(self, text: str) -> str:
        text = re.sub(r'sk-[A-Za-z0-9_-]{48,}', 'sk-***REDACTED***', text)
        return text

# NLP
class NLPProcessor:
    def __init__(self):
        self.command_patterns = {
            'copy': ['/copy', 'copy to clipboard'],
            'paste': ['/paste', 'paste from clipboard'],
            'pdf': ['/pdf', 'read pdf'],
            'memory': ['/memory', 'save conversation'],
            'help': ['/help', 'show commands'],
            'diagnose': ['/diagnose', 'check network', 'test dns'],
        }
    def detect_command(self, text: str) -> Optional[str]:
        text_lower = text.lower()
        for cmd, patterns in self.command_patterns.items():
            for pattern in patterns:
                if pattern in text_lower:
                    return cmd
        return None

# ML
class MLEngine:
    def __init__(self):
        self.user_patterns = {'commands': Counter(), 'times': Counter(), 'topics': Counter()}
        self.interaction_history = []
        self.model_file = ML_DIR / "user_model.pkl"
        self.load_model()
    def load_model(self):
        if self.model_file.exists():
            try:
                with open(self.model_file, 'rb') as f:
                    data = pickle.load(f)
                    self.user_patterns = data.get('patterns', self.user_patterns)
                logger.info("ML model loaded")
            except Exception as e:
                logger.error(f"ML load failed: {e}")
    def save_model(self):
        try:
            with open(self.model_file, 'wb') as f:
                pickle.dump({'patterns': self.user_patterns}, f)
            logger.info("ML model saved")
        except Exception as e:
            logger.error(f"ML save failed: {e}")
    def record_interaction(self, user_input: str, response: str, command: Optional[str] = None):
        if command:
            self.user_patterns['commands'][command] += 1
    def predict_next_command(self) -> Optional[str]:
        if not self.user_patterns['commands']:
            return None
        return self.user_patterns['commands'].most_common(1)[0][0]

# Mood
@dataclass
class MoodTheme:
    name: str
    accent: str
    rain_color: str
    reply_color: str

THEMES = {
    "neutral": MoodTheme("neutral", "green", "green", "green"),
    "warm": MoodTheme("warm", "cyan", "cyan", "cyan"),
    "focused": MoodTheme("focused", "bright_cyan", "bright_cyan", "bright_cyan"),
    "joy": MoodTheme("joy", "magenta", "magenta", "magenta"),
    "warning": MoodTheme("warning", "yellow", "yellow", "yellow"),
}

def infer_mood(text: str) -> str:
    if not text:
        return "neutral"
    t = text.lower()
    if any(w in t for w in ["error", "fail"]):
        return "warning"
    if any(w in t for w in ["success", "done"]):
        return "joy"
    return "neutral"

# Memory
@dataclass
class ConversationMemory:
    timestamp: str
    role: str
    content: str
    metadata: Dict = field(default_factory=dict)

class MemoryManager:
    def __init__(self):
        self.current_session = []
    def add_memory(self, role: str, content: str):
        self.current_session.append(ConversationMemory(timestamp=datetime.now().isoformat(), role=role, content=content))
    def save_session(self):
        filepath = MEMORY_DIR / f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(filepath, 'w') as f:
            json.dump([asdict(m) for m in self.current_session], f, indent=2)
        return str(filepath)

# PDF
class PDFProcessor:
    def extract_text(self, filepath: str) -> str:
        if not PDF_SUPPORT:
            raise Exception("pdfplumber not installed")
        try:
            text_parts = []
            with pdfplumber.open(filepath) as pdf:
                for page_num, page in enumerate(pdf.pages, 1):
                    text = page.extract_text()
                    if text:
                        text_parts.append(f"--- Page {page_num} ---\n{text}")
            return "\n\n".join(text_parts)
        except Exception as e:
            raise Exception(f"PDF extraction failed: {e}")
    def list_pdfs(self) -> List[str]:
        return [str(p) for p in sorted(PDF_DIR.glob("*.pdf"))]

# Clipboard
class ClipboardManager:
    @staticmethod
    def copy(text: str) -> bool:
        if not CLIPBOARD_SUPPORT:
            raise Exception("pyperclip not installed")
        try:
            pyperclip.copy(text)
            return True
        except Exception as e:
            raise Exception(f"Copy failed: {e}")
    @staticmethod
    def paste() -> str:
        if not CLIPBOARD_SUPPORT:
            raise Exception("pyperclip not installed")
        return pyperclip.paste()

# HTTP
def create_session() -> requests.Session:
    session = requests.Session()
    retry = Retry(total=2, backoff_factor=0.3, status_forcelist=[500, 502, 503, 504])
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session

# LLM Client with DNS awareness
class UnifiedLLMClient:
    def __init__(self, security_manager):
        self.session = create_session()
        self.security = security_manager
        self.dns_cache = {}

    def check_dns(self, url: str) -> Tuple[bool, Optional[str]]:
        """Check DNS resolution for URL"""
        try:
            from urllib.parse import urlparse
            hostname = urlparse(url).hostname
            if hostname in self.dns_cache:
                return True, None
            success, ip, error = NetworkDiagnostics.resolve_hostname(hostname)
            if success:
                self.dns_cache[hostname] = ip
            return success, error
        except Exception as e:
            return False, str(e)

    def select_backend(self) -> str:
        if config.offline_mode:
            return 'offline'
        if config.active_backend != 'auto':
            return config.active_backend

        # Check llama.cpp first (no DNS needed)
        try:
            r = self.session.get(f"{config.llama_base_url}/health", timeout=2)
            if r.status_code == 200:
                return 'llama'
        except:
            pass

        # Check OpenAI DNS
        dns_ok, error = self.check_dns(config.openai_base_url)
        if dns_ok and config.openai_api_key:
            return 'openai'

        return 'offline'

    def chat_once(self, messages, temperature=None, max_tokens=None) -> str:
        backend = self.select_backend()

        if backend == 'offline':
            return ("[OFFLINE MODE] No LLM backend available.\n\n"
                    "Options:\n"
                    "  1. Set OpenAI key in config\n"
                    "  2. Start llama.cpp: llama-server -m model.gguf\n"
                    "  3. Run /diagnose to check connectivity")

        temperature = temperature if temperature else config.llm_temp
        max_tokens = max_tokens if max_tokens else config.llm_max_tokens

        try:
            if backend == 'openai':
                if not config.openai_api_key or not config.openai_api_key.startswith('sk-'):
                    raise ValueError("Invalid or missing OpenAI API key")

                dns_ok, error = self.check_dns(config.openai_base_url)
                if not dns_ok:
                    raise DNSError(f"Cannot resolve api.openai.com: {error}")

                headers = {"Authorization": f"Bearer {config.openai_api_key}", "Content-Type": "application/json"}
                payload = {"model": config.openai_model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
                r = self.session.post(f"{config.openai_base_url}/chat/completions", headers=headers, json=payload, timeout=config.llm_timeout)

                # Better 404 handling
                if r.status_code == 404:
                    raise Exception(
                        "404 Not Found\n\n"
                        "Possible causes:\n"
                        "  • API key is invalid, expired, or revoked\n"
                        "  • Model 'gpt-4' not available on your account\n"
                        "  • Endpoint URL is incorrect\n\n"
                        "Solutions:\n"
                        "  • Get a valid API key: platform.openai.com/api-keys\n"
                        "  • Try a different model (config.openai_model)\n"
                        "  • Use local llama.cpp instead"
                    )
                elif r.status_code == 401:
                    raise Exception("401 Unauthorized - API key is invalid")

                r.raise_for_status()
                return r.json()['choices'][0]['message']['content']
            else:
                payload = {"model": config.llama_model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
                r = self.session.post(f"{config.llama_base_url}/v1/chat/completions", json=payload, timeout=config.llm_timeout)
                r.raise_for_status()
                return r.json()['choices'][0]['message']['content']
        except DNSError:
            raise
        except Exception as e:
            raise Exception(f"LLM error: {e}")

    def chat_stream(self, messages, temperature=None, max_tokens=None):
        backend = self.select_backend()

        if backend == 'offline':
            yield "[OFFLINE MODE] No LLM available. Run /diagnose to check network."
            return

        try:
            if backend == 'openai':
                dns_ok, error = self.check_dns(config.openai_base_url)
                if not dns_ok:
                    yield f"[DNS ERROR] Cannot resolve api.openai.com: {error}"
                    return

            # Stream normally
            for token in self._do_stream(backend, messages, temperature, max_tokens):
                yield token
        except Exception as e:
            yield f"[ERROR] {e}"

    def _do_stream(self, backend, messages, temperature, max_tokens):
        temperature = temperature if temperature else config.llm_temp
        max_tokens = max_tokens if max_tokens else config.llm_max_tokens

        if backend == 'openai':
            headers = {"Authorization": f"Bearer {config.openai_api_key}", "Content-Type": "application/json"}
            payload = {"model": config.openai_model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens, "stream": True}
            r = self.session.post(f"{config.openai_base_url}/chat/completions", headers=headers, json=payload, timeout=config.llm_timeout, stream=True)
            r.raise_for_status()
            for line in r.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data: "):
                    continue
                data_str = line[6:]
                if data_str == "[DONE]":
                    break
                try:
                    data = json.loads(data_str)
                    delta = data['choices'][0]['delta']
                    if 'content' in delta and delta['content'] is not None:
                        yield str(delta['content'])
                except:
                    continue
        else:
            payload = {"model": config.llama_model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens, "stream": True}
            r = self.session.post(f"{config.llama_base_url}/v1/chat/completions", json=payload, timeout=config.llm_timeout, stream=True)
            r.raise_for_status()
            for line in r.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data: "):
                    continue
                data_str = line[6:]
                if data_str == "[DONE]":
                    break
                try:
                    data = json.loads(data_str)
                    delta = data['choices'][0]['delta']
                    if 'content' in delta and delta['content'] is not None:
                        yield str(delta['content'])
                except:
                    continue

# Matrix Rain
MATRIX_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ$+-*/=<>#_"

class MatrixRain:
    def __init__(self):
        self.last_resize = (0, 0)
        self.y, self.length, self.speed, self.active = [], [], [], []
    def resize(self, width, height):
        width, height = max(1, width), max(1, height)
        self.y = [random.randint(0, height) for _ in range(width)]
        self.length = [random.randint(4, max(6, height // 2)) for _ in range(width)]
        self.speed = [random.randint(1, 3) for _ in range(width)]
        self.active = [random.random() < config.rain_density for _ in range(width)]
        self.last_resize = (width, height)
    def step(self, width, height):
        if (width, height) != self.last_resize:
            self.resize(width, height)
        for x in range(width):
            if random.random() < 0.02:
                self.active[x] = random.random() < config.rain_density
            if not self.active[x]:
                continue
            self.y[x] += self.speed[x]
            if self.y[x] - self.length[x] > height:
                self.y[x] = 0
                self.length[x] = random.randint(4, max(6, height // 2))
                self.speed[x] = random.randint(1, 3)
    def frame(self, width, height, theme):
        if not config.enable_rain or height <= 0:
            return Text("")
        self.step(width, height)
        rows = [bytearray(b" " * width) for _ in range(height)]
        for x in range(width):
            if not self.active[x]:
                continue
            head, trail = self.y[x], self.length[x]
            for t in range(trail):
                yy = head - t
                if 0 <= yy < height:
                    rows[yy][x] = ord(random.choice(MATRIX_CHARS))
        out = Text()
        for r in rows:
            out.append(r.decode("ascii") + "\n", style=theme.rain_color)
        return out

# Self-Coder
class SelfCoder:
    def __init__(self, client):
        self.client = client
        self.script_path = Path(__file__)
        self.backup_dir = self.script_path.parent / ".backups"
        self.backup_dir.mkdir(exist_ok=True)
    def create_backup(self) -> str:
        backup_path = self.backup_dir / f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.py"
        with open(self.script_path, 'r') as f:
            with open(backup_path, 'w') as bf:
                bf.write(f.read())
        return str(backup_path)
    def apply_patch(self, description, live=None, transcript=None, theme=None):
        def feedback(msg):
            if live and transcript and theme:
                transcript[-1] = Text(msg, style="bold " + theme.accent)
                live.update(render_screen(MatrixRain(), theme, transcript, ""))
        feedback(f"SUE: [ANALYZING] {description}")
        code = open(self.script_path, 'r').read()  # Full code, no truncation
        backup = self.create_backup()
        feedback("SUE: [CONSULTING AI]")
        prompt = f"Modify code: {description}\n\nReturn JSON: {{\"modifications\": [{{\"old_code\": \"...\", \"new_code\": \"...\", \"description\": \"...\"}}]}}\n\nCode:\n```python\n{code}\n```"
        try:
            response = self.client.chat_once([
                {"role": "system", "content": "Return only valid JSON. No extra text."},
                {"role": "user", "content": prompt}
            ], temperature=0.2, max_tokens=2000)
            match = re.search(r'\{.*\}', response, re.DOTALL)
            if not match:
                feedback("SUE: [ERROR] No valid JSON in response")
                return {"success": False, "error": "No JSON", "backup": backup}
            mods = json.loads(match.group(0))
            modified = code
            changes = []
            for idx, mod in enumerate(mods.get("modifications", []), 1):
                old = mod.get("old_code", "")
                new = mod.get("new_code", "")
                desc = mod.get("description", "")
                feedback(f"SUE: [{idx}] Applying: {desc}")
                if old in modified:
                    modified = modified.replace(old, new, 1)  # Simple replace; consider regex for context in future
                    changes.append(desc)
                else:
                    feedback("SUE: [ERROR] Code match failed for change")
                    return {"success": False, "error": "Match failed", "backup": backup}
            with open(self.script_path, 'w') as f:
                f.write(modified)
            feedback(f"SUE: [SUCCESS] Applied {len(changes)} changes\nBackup: {backup}")
            return {"success": True, "changes": changes, "backup": backup}
        except json.JSONDecodeError as e:
            feedback(f"SUE: [ERROR] Invalid JSON: {str(e)}")
            return {"success": False, "error": f"JSON decode failed: {str(e)}", "backup": backup}
        except Exception as e:
            feedback(f"SUE: [ERROR] {str(e)}")
            return {"success": False, "error": str(e), "backup": backup}

# ==================== PLUGIN SYSTEM ====================

@dataclass
class PluginMetadata:
    """Metadata for plugin identification"""
    name: str
    version: str
    author: str
    description: str
    commands: List[str] = field(default_factory=list)

class BasePlugin:
    """Base class for all SUE Terminal plugins"""

    def __init__(self):
        self._initialized = False
        self._commands = {}

    @property
    def metadata(self) -> PluginMetadata:
        """Return plugin metadata - must be implemented"""
        raise NotImplementedError

    def initialize(self, context: Dict[str, Any]) -> bool:
        """Initialize the plugin - must be implemented"""
        raise NotImplementedError

    def register_command(self, command: str, handler: Callable) -> None:
        """Register a command handler"""
        self._commands[command] = handler

    def get_command_handler(self, command: str) -> Optional[Callable]:
        """Get handler for a command"""
        return self._commands.get(command)

    def handle_command(self, command: str, args: List[str], context: Dict[str, Any]) -> Optional[Text]:
        """Handle a command from user input"""
        handler = self.get_command_handler(command)
        if handler:
            return handler(args, context)
        return None

    def on_startup(self, context: Dict[str, Any]) -> None:
        """Called when application starts"""
        pass

    def on_shutdown(self, context: Dict[str, Any]) -> None:
        """Called when application exits"""
        pass

    def on_message(self, message: str, context: Dict[str, Any]) -> Optional[str]:
        """Process user message before sending to LLM"""
        return None

    def on_response(self, response: str, context: Dict[str, Any]) -> Optional[str]:
        """Process LLM response"""
        return None

class PluginManager:
    """Manages plugin lifecycle"""

    def __init__(self, plugins_dir: Path, console: Console):
        self.plugins_dir = plugins_dir
        self.console = console
        self.plugins: Dict[str, Any] = {}  # BasePlugin instances
        self.command_map: Dict[str, str] = {}
        self.plugins_dir.mkdir(parents=True, exist_ok=True)

    def discover_plugins(self) -> List[Path]:
        """Find all plugin files"""
        plugin_files = []
        for file_path in self.plugins_dir.glob("*.py"):
            if file_path.name.startswith("_") or file_path.name == "__init__.py":
                continue
            plugin_files.append(file_path)
        return plugin_files

    def load_plugin(self, plugin_path: Path) -> Optional[Any]:
        """Load a single plugin from file"""
        try:
            import importlib.util
            module_name = plugin_path.stem
            spec = importlib.util.spec_from_file_location(module_name, plugin_path)
            if spec is None or spec.loader is None:
                return None
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
            plugin_class = getattr(module, "Plugin", None)
            if plugin_class is None:
                return None
            return plugin_class()
        except Exception as e:
            self.console.print(f"[yellow]Plugin load error {plugin_path}: {e}[/yellow]")
            return None

    def register_plugin(self, plugin: Any, context: Dict[str, Any]) -> bool:
        """Register and initialize a plugin"""
        try:
            if not plugin.initialize(context):
                return False
            self.plugins[plugin.metadata.name] = plugin
            for command in plugin.metadata.commands:
                if command in self.command_map:
                    self.console.print(f"[yellow]Command {command} already registered[/yellow]")
                    continue
                self.command_map[command] = plugin.metadata.name
            self.console.print(f"[green]✓ Plugin: {plugin.metadata.name} v{plugin.metadata.version}[/green]")
            return True
        except Exception as e:
            self.console.print(f"[red]Plugin register error: {e}[/red]")
            return False

    def load_all_plugins(self, context: Dict[str, Any]) -> int:
        """Load all plugins from directory"""
        plugin_files = self.discover_plugins()
        if not plugin_files:
            return 0
        loaded_count = 0
        for plugin_path in plugin_files:
            plugin = self.load_plugin(plugin_path)
            if plugin and self.register_plugin(plugin, context):
                loaded_count += 1
        for plugin in self.plugins.values():
            try:
                plugin.on_startup(context)
            except:
                pass
        return loaded_count

    def handle_command(self, user_input: str, context: Dict[str, Any]) -> Optional[Text]:
        """Route command to plugin"""
        parts = user_input.split(maxsplit=1)
        command = parts[0].lower()
        args = parts[1].split() if len(parts) > 1 else []
        plugin_name = self.command_map.get(command)
        if plugin_name is None:
            return None
        plugin = self.plugins.get(plugin_name)
        if plugin is None:
            return None
        try:
            return plugin.handle_command(command, args, context)
        except Exception as e:
            return Text(f"Plugin error: {e}", style="bold red")

    def process_message_hooks(self, message: str, context: Dict[str, Any]) -> str:
        """Run on_message hooks"""
        result = message
        for plugin in self.plugins.values():
            try:
                modified = plugin.on_message(result, context)
                if modified is not None:
                    result = modified
            except:
                pass
        return result

    def process_response_hooks(self, response: str, context: Dict[str, Any]) -> str:
        """Run on_response hooks"""
        result = response
        for plugin in self.plugins.values():
            try:
                modified = plugin.on_response(result, context)
                if modified is not None:
                    result = modified
            except:
                pass
        return result

    def shutdown_all(self, context: Dict[str, Any]) -> None:
        """Shutdown all plugins"""
        for plugin in self.plugins.values():
            try:
                plugin.on_shutdown(context)
            except:
                pass

    def list_plugins(self) -> List[PluginMetadata]:
        """Get metadata for all loaded plugins"""
        return [plugin.metadata for plugin in self.plugins.values()]

# ==================== END PLUGIN SYSTEM ====================

# Rendering
def render_screen(rain, theme, transcript, prompt, show_input_hint=False):
    term_width, term_height = console.width, console.height
    padding = 4
    inner_width, inner_height = max(1, term_width - padding), max(1, term_height - padding)

    mode = "OFFLINE" if config.offline_mode else "ONLINE"
    header = Text(f"SUE v5.0 {mode} | Plugin System\n", style="bold " + theme.accent)
    sep = Text("─" * inner_width + "\n", style=theme.accent)

    options = console.options.update_width(inner_width)
    trans_overlay = Text()
    i = len(transcript) - 1
    while i >= 0:
        candidate = transcript[i]
        combined = candidate + Text("\n") + trans_overlay
        if len(console.render_lines(header + combined + sep, options)) > (inner_height - 5):
            break
        trans_overlay = combined
        i -= 1

    # Input area with visual hint
    if show_input_hint:
        input_hint = Text()
        input_hint.append("┌", style="dim " + theme.accent)
        input_hint.append(" ENTER MESSAGE BELOW ", style="bold white")
        input_hint.append("┐\n", style="dim " + theme.accent)
        prompt_t = Text(f"│ >> {prompt}", style="bold " + theme.accent)
    else:
        input_hint = Text()
        prompt_t = Text(f">> {prompt}", style="bold " + theme.accent)

    overlay = header + trans_overlay + sep + input_hint + prompt_t
    overlay_lines = len(console.render_lines(overlay, options))
    rain_height = max(0, inner_height - overlay_lines)
    bg = rain.frame(width=inner_width, height=rain_height, theme=theme)
    content = bg + overlay
    return Panel(Align.left(content), title="[bold " + theme.accent + "]SUE TERMINAL[/bold " + theme.accent + "]", border_style=theme.accent, padding=(1, 1), expand=True, height=term_height, width=term_width)

def read_input_live(live, rain, theme, transcript):
    # Show input hint in panel
    live.update(render_screen(rain, theme, transcript, "", show_input_hint=True))

    # Stop live display
    live.stop()

    # Print clear input box
    console.print()
    console.print(f"[bold {theme.accent}]╔{'═' * 50}╗[/bold {theme.accent}]")
    console.print(f"[bold {theme.accent}]║[/bold {theme.accent}] [bold white]TYPE HERE:[/bold white] ", end="")

    try:
        user_input = input().strip()
    except (EOFError, KeyboardInterrupt):
        user_input = "exit"
    finally:
        console.print(f"[bold {theme.accent}]╚{'═' * 50}╝[/bold {theme.accent}]")
        live.start()

    return user_input

# Main
def main():
    error_handler = ErrorHandler()
    security = SecurityManager()
    nlp = NLPProcessor()
    ml_engine = MLEngine() if config.enable_ml else None

    client = UnifiedLLMClient(security)
    memory = MemoryManager()
    pdf = PDFProcessor()
    clipboard = ClipboardManager()
    rain = MatrixRain()
    self_coder = SelfCoder(client)

    # Initialize plugin system
    plugin_manager = PluginManager(PLUGIN_DIR, console)
    plugin_context = {
        "config": config,
        "console": console,
        "theme": THEMES['warm'],
        "base_dir": BASE_DIR,
        "client": client,
        "memory": memory
    }
    plugins_loaded = plugin_manager.load_all_plugins(plugin_context)

    transcript = []
    theme = THEMES["neutral"]
    history = [{"role": "system", "content": "You are Sue - helpful AI assistant"}]

    def push_history(role, content):
        history.append({"role": role, "content": content})
        memory.add_memory(role, content)
        # Preserve system prompt
        if len(history) > config.history_turns * 2 + 1:
            del history[1:len(history) - config.history_turns * 2]

    def help_text():
        plugin_cmds = ""
        if plugins_loaded > 0:
            plugin_cmds = f"\n\nPlugins ({plugins_loaded} loaded):\n/plugins - List plugins"
        return f"""SUE v5.0 Commands:
/help - Show help
/diagnose - Run network diagnostics
/offline on|off - Toggle offline mode
/backend llama|openai|auto - Switch LLM
/copy <text> - Clipboard
/paste - Paste
/pdf list - List PDFs
/pdf read <file> - Read PDF
/memory save - Save session
/code patch <desc> - Modify code
/stats - ML statistics{plugin_cmds}

DNS Issues? Run: /diagnose

exit | quit"""

    with Live(render_screen(rain, theme, transcript, ""), refresh_per_second=10, console=console) as live:  # Lower FPS for performance
        # Startup warnings and checks
        warnings = []
        if not PDF_SUPPORT:
            warnings.append("Warning: PDF support disabled—install pdfplumber.")
        if not CLIPBOARD_SUPPORT:
            warnings.append("Warning: Clipboard support disabled—install pyperclip.")
        if warnings:
            transcript.append(Text("SUE: " + "\n".join(warnings), style="bold " + THEMES['warning'].accent))

        backend = client.select_backend()
        if backend == 'offline':
            transcript.append(Text("SUE: ⚠️ No LLM backend available. Running in OFFLINE mode.\nRun /diagnose to check network issues.", style="bold " + THEMES['warning'].accent))
        else:
            msg = f"SUE: v5.0 ready! Backend: {backend} | Plugins: {plugins_loaded}\nType /help for commands"
            if plugins_loaded > 0:
                msg += " | /plugins to list plugins"
            transcript.append(Text(msg, style="bold " + THEMES['warm'].accent))

        live.update(render_screen(rain, theme, transcript, ""))

        while True:
            try:
                user_in = read_input_live(live, rain, theme, transcript)
                if not user_in:
                    continue

                low = user_in.lower()
                if low in {"exit", "quit"}:
                    if ml_engine:
                        ml_engine.save_model()
                    memory.save_session()
                    plugin_manager.shutdown_all(plugin_context)
                    transcript.append(Text("SUE: Goodbye!", style="bold " + THEMES['joy'].accent))
                    live.update(render_screen(rain, theme, transcript, ""))
                    time.sleep(0.5)
                    break

                if low == "/help":
                    transcript.append(Text(f"SUE:\n{help_text()}", style="bold " + THEMES['warm'].accent))
                    live.update(render_screen(rain, theme, transcript, ""))
                    continue

                if low == "/plugins":
                    plugins = plugin_manager.list_plugins()
                    if plugins:
                        output = f"Loaded Plugins ({len(plugins)}):\n"
                        for p in plugins:
                            output += f"\n• {p.name} v{p.version}\n"
                            output += f"  {p.description}\n"
                            if p.commands:
                                output += f"  Commands: {', '.join(p.commands)}\n"
                    else:
                        output = f"No plugins loaded.\n\nTo add plugins:\n1. Create plugin in {PLUGIN_DIR}\n2. See weather_plugin.py or notes_plugin.py for examples\n3. Restart SUE"
                    transcript.append(Text(f"SUE:\n{output}", style="bold " + THEMES['warm'].accent))
                    live.update(render_screen(rain, theme, transcript, ""))
                    continue

                # Try plugin commands first (before other commands)
                if user_in.startswith('/'):
                    plugin_response = plugin_manager.handle_command(user_in, {**plugin_context, "theme": theme})
                    if plugin_response:
                        transcript.append(plugin_response)
                        live.update(render_screen(rain, theme, transcript, ""))
                        continue

                if low == "/diagnose":
                    transcript.append(Text("SUE: Running network diagnostics...", style="bold " + THEMES['focused'].accent))
                    live.update(render_screen(rain, theme, transcript, ""))

                    results = NetworkDiagnostics.diagnose_all()

                    # Format results
                    output = "NETWORK DIAGNOSTICS\n" + "="*40 + "\n\n"
                    output += "DNS Resolution Tests:\n"
                    for name, test in results["dns_tests"].items():
                        status = "✓" if test["success"] else "✗"
                        output += f"  {status} {name}: {test['hostname']}"
                        if test["success"]:
                            output += f" → {test['ip']}\n"
                        else:
                            output += f" → FAILED: {test['error']}\n"

                    output += "\nConnectivity Tests:\n"
                    for name, test in results["connectivity_tests"].items():
                        status = "✓" if test["success"] else "✗"
                        output += f"  {status} {name}: {test['url']}\n"
                        if not test["success"]:
                            output += f"      Error: {test['error']}\n"

                    if results["recommendations"]:
                        output += "\nRecommendations:\n"
                        for rec in results["recommendations"]:
                            output += f"  • {rec}\n"
                    else:
                        output += "\n✓ All systems operational!\n"

                    transcript[-1] = Text(f"SUE:\n{output}", style="bold " + THEMES['warm'].accent)
                    live.update(render_screen(rain, theme, transcript, ""))
                    continue

                if low.startswith("/offline"):
                    parts = user_in.split()
                    if len(parts) >= 2:
                        config.offline_mode = parts[1] == "on"
                        mode = "ENABLED" if config.offline_mode else "DISABLED"
                        transcript.append(Text(f"SUE: Offline mode {mode}", style="bold " + THEMES['warm'].accent))
                    else:
                        mode = "ON" if config.offline_mode else "OFF"
                        transcript.append(Text(f"SUE: Offline mode is {mode}", style="bold " + THEMES['warm'].accent))
                    live.update(render_screen(rain, theme, transcript, ""))
                    continue

                if low.startswith("/backend"):
                    parts = user_in.split()
                    if len(parts) >= 2:
                        config.active_backend = parts[1]
                        transcript.append(Text(f"SUE: Backend set to: {parts[1]}", style="bold " + THEMES['warm'].accent))
                    else:
                        current = client.select_backend()
                        transcript.append(Text(f"SUE: Current backend: {current}", style="bold " + THEMES['warm'].accent))
                    live.update(render_screen(rain, theme, transcript, ""))
                    continue

                if low.startswith("/copy"):
                    try:
                        text = user_in[6:].strip()
                        clipboard.copy(text)
                        transcript.append(Text("SUE: ✓ Copied!", style="bold " + THEMES['joy'].accent))
                    except Exception as e:
                        transcript.append(Text(f"SUE: {error_handler.handle(e, 'copy')}", style="bold " + THEMES['warning'].accent))
                    live.update(render_screen(rain, theme, transcript, ""))
                    continue

                if low == "/paste":
                    try:
                        pasted = clipboard.paste()
                        transcript.append(Text(f"SUE: {pasted}", style="bold " + THEMES['warm'].accent))
                    except Exception as e:
                        transcript.append(Text(f"SUE: {error_handler.handle(e, 'paste')}", style="bold " + THEMES['warning'].accent))
                    live.update(render_screen(rain, theme, transcript, ""))
                    continue

                if low.startswith("/pdf"):
                    try:
                        parts = user_in.split(maxsplit=2)
                        if len(parts) < 2:
                            transcript.append(Text("SUE: /pdf list | /pdf read <file>", style="bold " + THEMES['warning'].accent))
                        elif parts[1] == "list":
                            pdfs = pdf.list_pdfs()
                            if pdfs:
                                pdf_list = "\n".join([f"{i+1}. {Path(p).name}" for i, p in enumerate(pdfs)])
                                transcript.append(Text(f"SUE: PDFs:\n{pdf_list}", style="bold " + THEMES['warm'].accent))
                            else:
                                transcript.append(Text(f"SUE: No PDFs in {PDF_DIR}", style="bold " + THEMES['warm'].accent))
                        elif parts[1] == "read" and len(parts) >= 3:
                            pdf_path = parts[2] if parts[2].startswith('/') else str(PDF_DIR / parts[2])
                            text = pdf.extract_text(pdf_path)
                            transcript.append(Text(f"SUE: ✓ PDF loaded ({len(text)} chars)", style="bold " + THEMES['warm'].accent))
                            push_history("user", f"PDF:\n{text[:5000]}")
                    except Exception as e:
                        transcript.append(Text(f"SUE: {error_handler.handle(e, 'pdf')}", style="bold " + THEMES['warning'].accent))
                    live.update(render_screen(rain, theme, transcript, ""))
                    continue

                if low.startswith("/memory"):
                    try:
                        filepath = memory.save_session()
                        transcript.append(Text(f"SUE: ✓ Saved: {filepath}", style="bold " + THEMES['joy'].accent))
                    except Exception as e:
                        transcript.append(Text(f"SUE: {error_handler.handle(e, 'memory')}", style="bold " + THEMES['warning'].accent))
                    live.update(render_screen(rain, theme, transcript, ""))
                    continue

                if low.startswith("/code"):
                    try:
                        parts = user_in.split(maxsplit=2)
                        if len(parts) >= 3 and parts[1] == "patch":
                            transcript.append(Text("SUE: Patching...", style="bold " + THEMES['focused'].accent))
                            live.update(render_screen(rain, theme, transcript, ""))
                            result = self_coder.apply_patch(parts[2], live, transcript, THEMES['focused'])
                            if result["success"]:
                                changes = "\n  ".join(result["changes"])
                                transcript[-1] = Text(f"SUE: ✓ Patch complete\nChanges: {changes}\nBackup: {result['backup']}", style="bold " + THEMES['joy'].accent)
                            else:
                                transcript[-1] = Text(f"SUE: ✗ Patch failed: {result['error']}\nBackup: {result['backup']}", style="bold " + THEMES['warning'].accent)
                    except Exception as e:
                        transcript[-1] = Text(f"SUE: {error_handler.handle(e, 'code')}", style="bold " + THEMES['warning'].accent)
                    live.update(render_screen(rain, theme, transcript, ""))
                    continue

                if low == "/stats" and ml_engine:
                    transcript.append(Text(f"SUE: Commands: {len(ml_engine.user_patterns['commands'])}\nTop: {ml_engine.predict_next_command()}", style="bold " + THEMES['warm'].accent))
                    live.update(render_screen(rain, theme, transcript, ""))
                    continue

                # Chat
                transcript.append(Text(f"YOU: {user_in}", style="bold " + theme.accent))

                # Process message through plugin hooks
                processed_message = plugin_manager.process_message_hooks(user_in, {**plugin_context, "theme": theme})

                push_history("user", processed_message)
                theme = THEMES["focused"]
                assistant_text = Text()
                assistant_text.append("SUE: ", style="bold " + theme.accent)
                transcript.append(assistant_text)

                full = ""
                try:
                    for tok in client.chat_stream(history):
                        if tok is not None:
                            assistant_text.append(str(tok), style=THEMES["focused"].reply_color)
                        transcript[-1] = assistant_text
                        live.update(render_screen(rain, theme, transcript, ""))
                    full = assistant_text.plain.replace("SUE: ", "", 1)
                except Exception as e:
                    error_msg = error_handler.handle(e, 'chat')
                    transcript[-1] = Text(f"SUE: {error_msg}", style="bold " + THEMES['warning'].accent)
                    live.update(render_screen(rain, theme, transcript, ""))
                    continue

                # Process response through plugin hooks
                full = plugin_manager.process_response_hooks(full, {**plugin_context, "theme": theme})

                if ml_engine:
                    ml_engine.record_interaction(user_in, full)
                push_history("assistant", full)

                mood = infer_mood(full)
                theme = THEMES.get(mood, THEMES["neutral"])
                recolored = Text()
                recolored.append("SUE: ", style="bold " + theme.accent)
                recolored.append(full, style=theme.reply_color)
                transcript[-1] = recolored
                live.update(render_screen(rain, theme, transcript, ""))

            except KeyboardInterrupt:
                transcript.append(Text("SUE: Interrupted. Type 'exit' to quit.", style="bold " + THEMES['warning'].accent))
                live.update(render_screen(rain, theme, transcript, ""))
            except Exception as e:
                error_msg = error_handler.handle(e, "main")
                transcript.append(Text(f"SUE: {error_msg}", style="bold " + THEMES['warning'].accent))
                live.update(render_screen(rain, theme, transcript, ""))

    if ml_engine:
        ml_engine.save_model()

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        console.print(f"\n[red]Fatal: {e}[/red]")
        sys.exit(1)
