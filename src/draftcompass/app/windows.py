"""Host the local board in WebView2 on Windows 11 x64."""

from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from inspect import signature
import json
import logging
import platform

from draftcompass.data.inputs import DataError

RUNTIME_ERROR = 'WebView2 could not start. Repair Microsoft Edge WebView2 Runtime and relaunch DraftCompass.'
LOG = logging.getLogger(__name__)


def parse_web_message(raw, allowed):
    if len(raw) > 4096:
        return None
    try:
        packet = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(packet, list) or len(packet) != 3:
        return None
    method, arguments, request_id = packet
    if (isinstance(method, str) and method in allowed and isinstance(arguments, list)
            and len(arguments) == allowed[method] and type(request_id) is int and 0 < request_id <= 2**31 - 1):
        return method, arguments, request_id
    return None


def show_window(html, bridge=None):
    if platform.system() != 'Windows' or platform.machine().upper() not in ('AMD64', 'X86_64'):
        raise DataError('This desktop prototype requires Windows 11 x64.')
    try:
        import webview
        from webview.guilib import initialize

        # The pywebview argument alone still allows MSHTML if WebView2 is missing.
        if initialize('edgechromium').renderer != 'edgechromium':
            raise DataError(RUNTIME_ERROR)
        from webview.platforms import winforms
        from System import Action
    except Exception as exc:
        raise DataError(RUNTIME_ERROR) from exc

    webview.settings['ALLOW_FILE_URLS'] = False
    webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = False
    window = webview.create_window(f"DraftCompass {version('draftcompass')}", html=html, width=1100, height=740,
                                   min_size=(640, 550))
    methods = {method.__name__: method for method in bridge.methods()} if bridge else {}
    allowed = {name: len(signature(method).parameters) for name, method in methods.items()}
    startup = {'ready': False, 'failure': False}

    def protect_window():
        # before_show runs synchronously on the UI thread, before WebView2 dispatches
        # initialization and navigation events. This adapter targets the pinned version.
        form = winforms.BrowserView.instances[window.uid]
        browser = form.browser
        control = browser.webview
        timer = winforms.WinForms.Timer()
        timer.Interval = 15000
        initial_navigation = None
        executor = ThreadPoolExecutor(max_workers=1) if methods else None

        def fail(*_):
            timer.Stop()
            startup['failure'] = True
            form.Close()

        def message(_, args):
            if not startup['ready'] or not (str(args.Source) == 'about:blank' or str(args.Source).startswith('data:text/html')):
                return
            request = parse_web_message(str(args.WebMessageAsJson), allowed)
            if request is None:
                return
            method, arguments, request_id = request

            def respond(future):
                try:
                    response = future.result()
                    data = json.dumps({'id': request_id, 'response': response}, allow_nan=False)
                    form.BeginInvoke(Action(lambda: control.CoreWebView2.PostWebMessageAsJson(data)))
                except Exception:
                    LOG.debug('The webview could not deliver a reply', exc_info=True)

            executor.submit(methods[method], *arguments).add_done_callback(respond)

        def initialized(sender, args):
            if not args.IsSuccess:
                fail()
                return
            core = sender.CoreWebView2
            core.Settings.IsWebMessageEnabled = bool(methods)
            core.NewWindowRequested -= browser.on_new_window_request
            core.NewWindowRequested += block_popup
            sender.AllowExternalDrop = False

        def block_popup(_, args):
            args.Handled = True

        def navigation_start(_, args):
            nonlocal initial_navigation
            uri = str(args.Uri)
            local_document = uri == 'about:blank' or uri.startswith('data:text/html')
            if initial_navigation is not None or args.IsUserInitiated or not local_document:
                args.Cancel = True
                return
            initial_navigation = args.NavigationId

        def navigation_end(_, args):
            if initial_navigation is None or args.NavigationId != initial_navigation:
                return
            timer.Stop()
            if args.IsSuccess:
                startup['ready'] = True
                if methods:
                    # Use JSON messages rather than pywebview's eval-based callbacks.
                    control.CoreWebView2.PostWebMessageAsJson('{"ready":true}')
            else:
                fail()

        control.NavigationStarting -= browser.on_navigation_start
        control.NavigationCompleted -= browser.on_navigation_completed
        control.WebMessageReceived -= browser.on_script_notify
        if methods:
            control.WebMessageReceived += message
        control.CoreWebView2InitializationCompleted += initialized
        control.NavigationStarting += navigation_start
        control.NavigationCompleted += navigation_end
        timer.Tick += fail

        def cleanup(*_):
            timer.Stop()
            timer.Dispose()
            if executor:
                executor.shutdown(wait=False, cancel_futures=True)

        form.FormClosed += cleanup
        timer.Start()

    window.events.before_show += protect_window
    try:
        webview.start(gui='edgechromium', http_server=False)
    except Exception as exc:
        LOG.debug('WebView2 startup failed', exc_info=True)
        raise DataError(RUNTIME_ERROR) from exc
    if startup['failure'] or not startup['ready']:
        raise DataError(RUNTIME_ERROR)
