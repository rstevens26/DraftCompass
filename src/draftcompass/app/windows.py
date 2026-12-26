"""Host the local board in WebView2 on Windows 11 x64."""

from concurrent.futures import ThreadPoolExecutor
from inspect import signature
import json
import logging
import platform
from tempfile import NamedTemporaryFile

from draftcompass.app.version import app_version
from draftcompass.data.inputs import DataError

LOG = logging.getLogger('draftcompass.startup')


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


def worker_reply(request_id, future):
    try:
        return json.dumps({'id': request_id, 'response': future.result()}, allow_nan=False)
    except Exception:
        LOG.debug('Local request failed', exc_info=True)
        return json.dumps({'id': request_id, 'response': {
            'ok': False, 'code': 'local_error', 'message': 'Local operation failed. Check your files and refresh Drafts.'
        }})


def show_window(html, bridge=None, *, bind_picker=None):
    if platform.system() != 'Windows' or platform.machine().upper() not in ('AMD64', 'X86_64'):
        raise DataError('This desktop prototype requires Windows 11 x64.')
    with NamedTemporaryFile(mode='w', encoding='utf-8', prefix='DraftCompass-startup-',
                            suffix='.log', delete=False) as log:
        handler = logging.StreamHandler(log)
        handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(name)s %(message)s'))
        handler.addFilter(lambda record: record.name in (LOG.name, 'pywebview'))
        root_log = logging.getLogger()
        old_level = LOG.level
        LOG.setLevel(logging.INFO)
        root_log.addHandler(handler)
        bootstrapping = callable(html)
        try:
            # Explicit draft bootstrap, bridge calls and teardown must share SQLite's owner thread.
            with ThreadPoolExecutor(max_workers=1) as worker:
                try:
                    if bootstrapping:
                        html, bridge = worker.submit(html).result()
                        bootstrapping = False
                    _open_window(html, bridge, bind_picker, worker)
                finally:
                    if bridge:
                        worker.submit(bridge.close).result()
        except Exception as exc:
            if bootstrapping and isinstance(exc, DataError):
                raise
            LOG.exception('DraftCompass window startup failed')
            raise DataError(f'DraftCompass could not open its Windows window. See the startup log at {log.name}.') from exc
        finally:
            root_log.removeHandler(handler)
            LOG.setLevel(old_level)
            handler.close()


def _open_window(html, bridge, bind_picker, executor):
    LOG.info('Importing pywebview')
    import webview
    from webview.guilib import initialize

    LOG.info('Loading WinForms and checking the WebView2 renderer')
    # The pywebview argument alone still allows MSHTML if WebView2 is missing.
    renderer = initialize('edgechromium').renderer
    if renderer != 'edgechromium':
        raise DataError(f'WebView2 renderer unavailable. pywebview selected {renderer}.')
    from webview.platforms import winforms
    from System import Action

    webview.settings['ALLOW_FILE_URLS'] = False
    webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = False
    LOG.info('Creating the DraftCompass window')
    window = webview.create_window(f"DraftCompass {app_version()}", html=html, width=1100, height=740,
                                   min_size=(640, 550))
    methods = {method.__name__: method for method in bridge.methods()} if bridge else {}
    allowed = {name: len(signature(method).parameters) for name, method in methods.items()}
    startup = {'ready': False, 'failure': None}

    def protect_window():
        # before_show runs synchronously on the UI thread, before WebView2 dispatches
        # initialization and navigation events. This adapter targets the pinned version.
        LOG.info('Configuring WebView2 startup and navigation')
        form = winforms.BrowserView.instances[window.uid]
        browser = form.browser
        control = browser.webview
        timer = winforms.WinForms.Timer()
        timer.Interval = 15000
        initial_navigation = None
        stage = 'WebView2 initialization'

        if bind_picker:
            def pick_file(folder=False, *, log=False):
                choices = []

                def choose():
                    if folder:
                        paths = window.create_file_dialog(webview.FileDialog.FOLDER)
                    elif log:
                        paths = window.create_file_dialog(webview.FileDialog.OPEN, file_types=('Caller logs (*.json)',))
                    else:
                        paths = window.create_file_dialog(webview.FileDialog.OPEN, file_types=('SQLite files (*.sqlite;*.db)',))
                    if paths:
                        choices.append(paths[0])

                form.Invoke(Action(choose))
                return choices[0] if choices else None

            bind_picker(pick_file, lambda: pick_file(True))

        def fail(reason):
            timer.Stop()
            startup['failure'] = reason
            LOG.error('%s', reason)
            form.Close()

        def timeout(*_):
            fail(f'Timed out waiting for {stage}.')

        def message(_, args):
            if not startup['ready'] or not (str(args.Source) == 'about:blank' or str(args.Source).startswith('data:text/html')):
                return
            request = parse_web_message(str(args.WebMessageAsJson), allowed)
            if request is None:
                return
            method, arguments, request_id = request

            def respond(future):
                try:
                    data = worker_reply(request_id, future)
                    form.BeginInvoke(Action(lambda: control.CoreWebView2.PostWebMessageAsJson(data)))
                except Exception:
                    LOG.debug('The webview could not deliver a reply', exc_info=True)

            executor.submit(methods[method], *arguments).add_done_callback(respond)

        def initialized(sender, args):
            nonlocal stage
            if not args.IsSuccess:
                fail(f'WebView2 initialization failed: {args.InitializationException}')
                return
            LOG.info('WebView2 initialization succeeded')
            stage = 'initial local navigation'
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
            LOG.info('Initial local navigation started')

        def navigation_end(_, args):
            if initial_navigation is None or args.NavigationId != initial_navigation:
                return
            timer.Stop()
            if args.IsSuccess:
                LOG.info('Initial local navigation completed')
                startup['ready'] = True
                if methods:
                    # Use JSON messages rather than pywebview's eval-based callbacks.
                    control.CoreWebView2.PostWebMessageAsJson('{"ready":true}')
            else:
                fail(f'Initial local navigation failed: {args.WebErrorStatus}')

        control.NavigationStarting -= browser.on_navigation_start
        control.NavigationCompleted -= browser.on_navigation_completed
        control.WebMessageReceived -= browser.on_script_notify
        if methods:
            control.WebMessageReceived += message
        control.CoreWebView2InitializationCompleted += initialized
        control.NavigationStarting += navigation_start
        control.NavigationCompleted += navigation_end
        timer.Tick += timeout

        def cleanup(*_):
            timer.Stop()
            timer.Dispose()

        form.FormClosed += cleanup
        timer.Start()

    window.events.before_show += protect_window
    LOG.info('Starting the Windows message loop')
    webview.start(gui='edgechromium', http_server=False)
    if startup['failure']:
        raise DataError(startup['failure'])
    if not startup['ready']:
        raise DataError('The Windows window closed before initial local navigation completed.')
