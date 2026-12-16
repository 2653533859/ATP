"""Redis cancellation signals for mobile-special runs."""

from app.services.cancellation import CancellationSignal, create_control_client as create_control_client

_signal = CancellationSignal("mobile-special")
request_cancel = _signal.request_cancel
is_cancel_requested = _signal.is_cancel_requested
clear_cancel_request = _signal.clear_cancel_request
