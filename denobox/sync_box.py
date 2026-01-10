"""Synchronous Denobox implementation."""

from __future__ import annotations

import atexit
import base64
import json
import subprocess
import threading
import weakref
from pathlib import Path
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Self

# Track all running instances for cleanup on interpreter exit
_running_instances: weakref.WeakSet[Denobox] = weakref.WeakSet()


def _cleanup_all_instances() -> None:
    """Clean up all running Denobox instances on interpreter exit."""
    for instance in list(_running_instances):
        try:
            instance.stop()
        except Exception:
            pass


atexit.register(_cleanup_all_instances)


class DenoboxError(Exception):
    """Error raised when JavaScript execution fails."""

    pass


class WasmModule:
    """Wrapper for a loaded WebAssembly module."""

    def __init__(self, box: Denobox, module_id: str, exports: dict[str, str]):
        self._box = box
        self._module_id = module_id
        self._exports = exports
        self._unloaded = False

    @property
    def module_id(self) -> str:
        """Get the module ID."""
        return self._module_id

    @property
    def exports(self) -> dict[str, str]:
        """Get the exported functions and their types."""
        return self._exports.copy()

    def call(self, func: str, *args: Any) -> Any:
        """Call an exported function.

        Args:
            func: Name of the function to call.
            *args: Arguments to pass to the function.

        Returns:
            The result of the function call.

        Raises:
            DenoboxError: If the function call fails or module is unloaded.
        """
        if self._unloaded:
            raise DenoboxError("WASM module has been unloaded")

        response = self._box._send_request(
            {
                "type": "call_wasm",
                "moduleId": self._module_id,
                "func": func,
                "args": list(args),
            }
        )

        if "error" in response:
            raise DenoboxError(response["error"])

        return response.get("result")

    def unload(self) -> None:
        """Unload the WASM module."""
        if self._unloaded:
            return

        response = self._box._send_request(
            {
                "type": "unload_wasm",
                "moduleId": self._module_id,
            }
        )

        if "error" in response:
            raise DenoboxError(response["error"])

        self._unloaded = True


class Denobox:
    """Synchronous wrapper for executing JavaScript in a Deno sandbox.

    Usage (context manager - recommended for scripts):
        with Denobox() as box:
            result = box.eval("1 + 1")
            print(result)  # 2

    Usage (REPL-friendly - auto-starts on first eval):
        box = Denobox()
        box.eval("1 + 1")  # Automatically starts the subprocess
        box.eval("2 + 2")
        box.close()  # Or just exit the interpreter - cleanup is automatic
    """

    def __init__(self):
        self._process: subprocess.Popen | None = None
        self._request_id = 0
        self._lock = threading.Lock()
        self._worker_path = Path(__file__).parent / "worker.js"

    def _ensure_started(self) -> None:
        """Start the subprocess if not already running."""
        if self._process is None:
            self.start()

    def start(self) -> None:
        """Start the Deno subprocess.

        Note: This is called automatically on first eval() if not already started.
        """
        if self._process is not None:
            raise DenoboxError("Denobox already started")

        # Run Deno with no permissions - fully sandboxed
        # The worker communicates via stdin/stdout only
        self._process = subprocess.Popen(
            ["deno", "run", str(self._worker_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,  # Line buffered
        )
        _running_instances.add(self)

    def stop(self) -> None:
        """Stop the Deno subprocess."""
        if self._process is None:
            return

        _running_instances.discard(self)

        try:
            # Send shutdown command
            self._send_request({"type": "shutdown"})
        except Exception:
            pass

        try:
            self._process.terminate()
            self._process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()

        self._process = None

    def close(self) -> None:
        """Stop the Deno subprocess. Alias for stop()."""
        self.stop()

    def __del__(self) -> None:
        """Clean up the subprocess when garbage collected."""
        try:
            self.stop()
        except Exception:
            pass

    def __enter__(self) -> "Denobox":
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.stop()

    def _send_request(self, request: dict) -> dict:
        """Send a request to the Deno worker and get response."""
        if self._process is None:
            raise DenoboxError("Denobox not started")

        with self._lock:
            self._request_id += 1
            request["id"] = self._request_id

            # Send request
            request_line = json.dumps(request) + "\n"
            self._process.stdin.write(request_line)
            self._process.stdin.flush()

            # Read response
            response_line = self._process.stdout.readline()
            if not response_line:
                stderr = self._process.stderr.read()
                raise DenoboxError(f"Deno process terminated unexpectedly: {stderr}")

            return json.loads(response_line)

    def eval(self, code: str) -> Any:
        """Evaluate JavaScript code and return the result.

        Args:
            code: JavaScript code to evaluate.

        Returns:
            The result of the evaluation, converted from JSON.

        Raises:
            DenoboxError: If the JavaScript code raises an error.
        """
        self._ensure_started()
        response = self._send_request({"type": "eval", "code": code})

        if "error" in response:
            raise DenoboxError(response["error"])

        return response.get("result")

    def load_wasm(
        self, path: str | None = None, wasm_bytes: bytes | None = None
    ) -> WasmModule:
        """Load a WebAssembly module.

        Args:
            path: Path to the WASM file (read by Python, not Deno).
            wasm_bytes: Raw WASM bytes to load directly.

        Returns:
            A WasmModule wrapper for calling exported functions.

        Raises:
            DenoboxError: If loading the module fails.
            FileNotFoundError: If the path doesn't exist.
        """
        self._ensure_started()
        if wasm_bytes is None:
            if path is None:
                raise DenoboxError("Either 'path' or 'wasm_bytes' must be provided")
            # Read the file in Python - Deno has no file system access
            wasm_bytes = Path(path).read_bytes()

        # Encode as base64 for JSON transport
        bytes_b64 = base64.b64encode(wasm_bytes).decode("ascii")

        response = self._send_request({"type": "load_wasm", "bytes": bytes_b64})

        if "error" in response:
            raise DenoboxError(response["error"])

        result = response.get("result", {})
        return WasmModule(
            box=self,
            module_id=result["moduleId"],
            exports=result["exports"],
        )
