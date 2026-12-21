"""Conversions done by the installed Microsoft Office (COM automation)."""
import threading
import winreg
from contextlib import contextmanager
from pathlib import Path

from .files import kind_of

# One Office job at a time (preview and conversion share the same applications).
_LOCK = threading.Lock()

_FORCE_DISABLE_MACROS = 3
_DUMMY_PASSWORD = "\x01no-password"  # makes protected files fail instead of showing a prompt


class OfficeError(Exception):
    pass


class Office:
    """Use as a context manager; Office apps are started on demand and closed on exit."""

    def __init__(self):
        self._apps = {}

    def __enter__(self):
        import pythoncom

        _LOCK.acquire()
        pythoncom.CoInitialize()
        return self

    def __exit__(self, *exc):
        import pythoncom

        try:
            for name, app in self._apps.items():
                try:
                    # PowerPoint is shared with the user: never close it while
                    # they have their own presentations open.
                    if name == "PowerPoint" and app.Presentations.Count > 0:
                        continue
                    app.Quit()
                except Exception:
                    pass
            self._apps.clear()
        finally:
            pythoncom.CoUninitialize()
            _LOCK.release()

    def _app(self, name):
        if name not in self._apps:
            import win32com.client

            try:
                app = win32com.client.DispatchEx(f"{name}.Application")
            except Exception as error:
                raise OfficeError(f"Microsoft {name} is not available on this PC") from error
            if name != "PowerPoint":
                app.Visible = False
                app.DisplayAlerts = 0
                app.AutomationSecurity = _FORCE_DISABLE_MACROS
            self._apps[name] = app
        return self._apps[name]

    def _open_word(self, source: Path):
        return self._app("Word").Documents.Open(
            str(source), ConfirmConversions=False, ReadOnly=True,
            AddToRecentFiles=False, PasswordDocument=_DUMMY_PASSWORD)

    def to_pdf(self, source, out) -> Path:
        source, out = Path(source).resolve(), Path(out).resolve()
        kind = kind_of(source)
        try:
            if kind == "word":
                doc = self._open_word(source)
                try:
                    doc.ExportAsFixedFormat(str(out), 17)
                finally:
                    doc.Close(0)
            elif kind == "slides":
                app = self._app("PowerPoint")
                previous = app.AutomationSecurity
                app.AutomationSecurity = _FORCE_DISABLE_MACROS
                try:
                    deck = app.Presentations.Open(str(source), True, False, False)
                    try:
                        deck.SaveAs(str(out), 32)
                    finally:
                        deck.Close()
                finally:
                    app.AutomationSecurity = previous
            elif kind == "sheet":
                book = self._app("Excel").Workbooks.Open(
                    str(source), UpdateLinks=0, ReadOnly=True, Password=_DUMMY_PASSWORD)
                try:
                    book.ExportAsFixedFormat(0, str(out))
                finally:
                    book.Close(False)
            else:
                raise OfficeError(f"{source.name} is not an Office document")
        except OfficeError:
            raise
        except Exception as error:
            raise OfficeError(_message(source, error)) from error
        return out

    def pdf_to_docx(self, source, out) -> Path:
        source, out = Path(source).resolve(), Path(out).resolve()
        try:
            word = self._app("Word")
            with _no_pdf_warning(word.Version):
                doc = self._open_word(source)
            try:
                doc.SaveAs2(str(out), 16)
            finally:
                doc.Close(0)
        except OfficeError:
            raise
        except Exception as error:
            raise OfficeError(_message(source, error)) from error
        return out


@contextmanager
def _no_pdf_warning(version: str):
    """Hide Word's "will now convert your PDF" prompt, which would hang a hidden Word.

    The user's own setting is put back afterwards.
    """
    name = "DisableConvertPDFWarning"
    path = rf"Software\Microsoft\Office\{version}\Word\Options"
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0,
                            winreg.KEY_READ | winreg.KEY_WRITE) as key:
        try:
            previous = winreg.QueryValueEx(key, name)
        except FileNotFoundError:
            previous = None
        winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)
        try:
            yield
        finally:
            if previous is None:
                winreg.DeleteValue(key, name)
            else:
                winreg.SetValueEx(key, name, 0, previous[1], previous[0])


def _message(source: Path, error: Exception) -> str:
    """Pull the readable text out of a COM error."""
    info = getattr(error, "excepinfo", None)
    detail = info[2] if info and info[2] else str(error)
    return f"Office could not convert {source.name}: {detail.strip()}"
