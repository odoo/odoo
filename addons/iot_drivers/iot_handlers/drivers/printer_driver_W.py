# Part of Odoo. See LICENSE file for full copyright and licensing details.

import contextlib
import logging
import time
from base64 import b64decode
from dataclasses import dataclass
import io
import subprocess
import win32print
import pywintypes
import ghostscript

from odoo.addons.iot_drivers.controllers.proxy import proxy_drivers
from odoo.addons.iot_drivers.iot_handlers.drivers.printer_driver_base import PrinterDriverBase
from odoo.addons.iot_drivers.tools import helpers
from odoo.tools.mimetypes import guess_mimetype
from odoo.addons.iot_drivers.iot_handlers.interfaces.printer_interface_W import win32print_lock

_logger = logging.getLogger(__name__)

# GetJob returns ERROR_INVALID_PARAMETER when the job is no longer in the queue
ERROR_INVALID_PARAMETER = 87
JOB_STATUS_DELETING = getattr(win32print, 'JOB_STATUS_DELETING', 0x00000004)
JOB_STATUS_DELETED = getattr(win32print, 'JOB_STATUS_DELETED', 0x00000100)


@dataclass
class _WinJob:
    """State of a raw print job sent to the Windows spooler.

    Each job owns its own printer handle: if the job ends up in a bad state
    (e.g. deleted from the queue while spooling), only this handle is affected
    and it is closed once the job is resolved.
    """
    handle: object
    action_unique_id: str | None
    started_at: float  # time.monotonic()
    last_progress_at: float  # time.monotonic() of the last observed change
    signature: tuple = ()  # (Status, Position, PagesPrinted) of the last poll
    last_status: int = 0


class PrinterDriver(PrinterDriverBase):
    # A job is considered stuck if nothing about it changes for `job_timeout_seconds`.
    # `job_hard_timeout_seconds` bounds the total time a job may spend in the queue.
    job_hard_timeout_seconds = 300

    def __init__(self, identifier, device):
        super().__init__(identifier, device)
        self.device_connection = self._compute_device_connection(device)
        self.device_name = device.get('identifier')
        self._jobs = {}

        self.receipt_protocol = 'escpos'
        if any(cmd in device['identifier'] for cmd in ['STAR', 'Receipt']):
            self.device_subtype = "receipt_printer"
        elif "ZPL" in device['identifier']:
            self.device_subtype = "label_printer"
        else:
            self.device_subtype = "office_printer"

    @classmethod
    def supported(cls, device):
        return True

    @staticmethod
    def _compute_device_connection(device):
        return 'direct' if device['port'].startswith(('USB', 'TMUSB', 'COM', 'LPT')) else 'network'

    def disconnect(self):
        self.send_status('disconnected', 'Printer was disconnected')
        for job_id in list(self._jobs):
            self._release_job(job_id)
        super().disconnect()

    def print_raw(self, data, action_unique_id=None):
        handle = job_id = None
        try:
            with win32print_lock:
                # A fresh handle per job: a handle left in a broken state by a job
                # deleted from the queue must not affect the following jobs.
                handle = win32print.OpenPrinter(self.device_name, {"DesiredAccess": win32print.PRINTER_ACCESS_USE})
                job_id = win32print.StartDocPrinter(handle, 1, ('Odoo', None, "RAW"))
                win32print.StartPagePrinter(handle)
                written = win32print.WritePrinter(handle, data)
                win32print.EndPagePrinter(handle)
                if written != len(data):
                    raise OSError(f"only {written}/{len(data)} bytes written to the spooler")
                win32print.EndDocPrinter(handle)
        except (pywintypes.error, OSError) as error:
            _logger.error("Error while printing raw data to printer %s: %s", self.device_name, error)
            if handle:
                with win32print_lock:
                    if job_id:
                        # Drops the partially spooled job instead of sending it to the printer
                        with contextlib.suppress(pywintypes.error):
                            win32print.AbortPrinter(handle)
                    with contextlib.suppress(pywintypes.error):
                        win32print.ClosePrinter(handle)
            self.send_status(status='error', message='ERROR_FAILED', action_unique_id=action_unique_id)
            return

        now = time.monotonic()
        self._jobs[job_id] = _WinJob(handle, action_unique_id, now, now)
        self.job_ids.append(job_id)

    def print_report(self, data):
        with win32print_lock:
            file_name = helpers.path_file('document.pdf')
            file_name.write_bytes(data)
            sumatra_pdf_path = helpers.path_file("SumatraPDF") / "SumatraPDF.exe"
            use_sumatra = sumatra_pdf_path.exists()

            args = [
                str(sumatra_pdf_path),
                "-print-to",
                self.device_name,
                str(file_name),
                "-silent",
                "-print-settings",
                "duplex"
            ] if use_sumatra else [
                "-dPrinted", "-dBATCH", "-dNOPAUSE", "-dNOPROMPT",
                "-q",
                "-sDEVICE#mswinpr2",
                f'-sOutputFile#%printer%{self.device_name}',
                f'{file_name}'
            ]

            _logger.debug("Printing report with %s using %s", "SumatraPDF" if use_sumatra else "Ghostscript", args)
            if use_sumatra:
                try:
                    subprocess.run(args, check=True)
                    self.send_status(status='success')
                except subprocess.CalledProcessError as error:
                    _logger.exception("Error while printing report, SumatraPDF args: %s, exit code: %s", args, error.returncode)
            else:
                stderr_buf = io.BytesIO()
                stdout_buf = io.BytesIO()
                stdout_log_level = logging.DEBUG
                try:
                    ghostscript.Ghostscript(*args, stdout=stdout_buf, stderr=stderr_buf)
                    self.send_status(status='success')
                except Exception:
                    _logger.exception("Error while printing report, ghostscript args: %s, error buffer: %s", args, stderr_buf.getvalue())
                    stdout_log_level = logging.ERROR  # some stdout value might contains relevant error information
                    self.send_status(status='error', message='ERROR_FAILED')
                    raise
                finally:
                    _logger.log(stdout_log_level, "Ghostscript stdout: %s", stdout_buf.getvalue())

    def _action_default(self, data):
        _logger.debug("_action_default called for printer %s", self.device_name)

        document = b64decode(data['document'])
        mimetype = guess_mimetype(document)
        action_unique_id = data.get('action_unique_id')
        if mimetype == 'application/pdf':
            self.print_report(document)
        else:
            self.print_raw(document, action_unique_id=action_unique_id)
        _logger.debug("_action_default finished with mimetype %s for printer %s", mimetype, self.device_name)
        return {'print_id': data['print_id']} if 'print_id' in data else {}

    def print_status(self, _data=None):
        """Prints the status ticket of the IoT Box on the current printer.

        :param _data: dict provided by the action route
        """
        if self.device_subtype == "receipt_printer":
            commands = self.RECEIPT_PRINTER_COMMANDS[self.receipt_protocol]
            self.print_raw(commands['center'] + (commands['title'] % b'IoT Box Test Receipt') + commands['cut'])
        elif self.device_type == "label_printer":
            self.print_raw("^XA^CI28 ^FT35,40 ^A0N,30 ^FDIoT Box Test Label^FS^XZ".encode())  # noqa: UP012
        else:
            self.print_raw("IoT Box Test Page".encode())  # noqa: UP012

    def _check_job_status(self, job_id):
        job = self._jobs.get(job_id)
        if not job:
            with contextlib.suppress(ValueError):
                self.job_ids.remove(job_id)
            return

        now = time.monotonic()
        try:
            with win32print_lock:
                info = win32print.GetJob(job.handle, job_id, win32print.JOB_INFO_1)
        except pywintypes.error as error:
            if error.winerror == ERROR_INVALID_PARAMETER:
                # The job left the queue. Windows removes printed jobs, so this is a
                # success unless we saw it being deleted before it disappeared.
                if job.last_status & (JOB_STATUS_DELETING | JOB_STATUS_DELETED):
                    self._finish_job(job_id, 'error', 'ERROR_CANCELLED')
                else:
                    self._finish_job(job_id, 'success')
            else:
                _logger.exception("Win32 error occurred while querying print job %s", job_id)
                self._finish_job(job_id, 'error', 'ERROR_UNKNOWN')
            return

        _logger.debug('job details for job id #%d: %s', job_id, info)
        status = info['Status']
        signature = (status, info['Position'], info['PagesPrinted'])
        if signature != job.signature:
            # Any change (status, position in the queue, pages printed) means the
            # job is progressing: restart its idle timeout.
            job.signature = signature
            job.last_progress_at = now
        job.last_status = status

        if status & win32print.JOB_STATUS_PRINTED:
            self._finish_job(job_id, 'success')
        elif status & (JOB_STATUS_DELETING | JOB_STATUS_DELETED):
            # Deleted from the Windows print queue by someone else
            self._finish_job(job_id, 'error', 'ERROR_CANCELLED')
        elif status & win32print.JOB_STATUS_ERROR:
            # Generic error, e.g. USB printer is not connected
            self._finish_job(job_id, 'error', 'ERROR_UNKNOWN', delete=True)
        elif (
            now - job.last_progress_at > self.job_timeout_seconds
            or now - job.started_at > self.job_hard_timeout_seconds
        ):
            # Print timeout, e.g. network printer is disconnected
            self._finish_job(job_id, 'error', 'ERROR_TIMEOUT', delete=True)

    def _release_job(self, job_id, delete=False):
        """Stop tracking a job and close its printer handle.

        :param delete: also remove the job from the Windows print queue
        :return: the released job, or None if it was not tracked
        """
        job = self._jobs.pop(job_id, None)
        with contextlib.suppress(ValueError):
            self.job_ids.remove(job_id)
        if not job:
            return None
        with win32print_lock:
            if delete:
                with contextlib.suppress(pywintypes.error):
                    win32print.SetJob(job.handle, job_id, 0, None, win32print.JOB_CONTROL_DELETE)
            with contextlib.suppress(pywintypes.error):
                win32print.ClosePrinter(job.handle)
        return job

    def _finish_job(self, job_id, status, message=None, delete=False):
        job = self._release_job(job_id, delete=delete)
        self.send_status(status=status, message=message, action_unique_id=job and job.action_unique_id)


proxy_drivers['printer'] = PrinterDriver
