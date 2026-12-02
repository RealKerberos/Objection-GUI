import io

from objection.gui.output import OutputLog


def test_complete_lines_are_stored_with_increasing_sequence_numbers():
    log = OutputLog()

    log.write('first\nsecond\n')

    data = log.since(0)
    assert [e['text'] for e in data['entries']] == ['first', 'second']
    assert [e['seq'] for e in data['entries']] == [1, 2]
    assert data['last'] == 2


def test_partial_line_is_held_until_newline_arrives():
    log = OutputLog()

    log.write('hel')
    assert log.since(0)['entries'] == []

    log.write('lo\n')
    assert [e['text'] for e in log.since(0)['entries']] == ['hello']


def test_since_returns_only_new_entries():
    log = OutputLog()
    log.write('a\n')
    seen = log.since(0)['last']

    log.write('b\n')

    data = log.since(seen)
    assert [e['text'] for e in data['entries']] == ['b']


def test_add_line_keeps_its_kind():
    log = OutputLog()

    log.add_line('> env', 'cmd')
    log.add_line('boom', 'error')

    kinds = [e['kind'] for e in log.since(0)['entries']]
    assert kinds == ['cmd', 'error']


def test_output_is_passed_through_to_original_stream():
    original = io.StringIO()
    log = OutputLog(passthrough=original)

    log.write('visible in terminal\n')
    log.add_line('also visible')

    assert original.getvalue() == 'visible in terminal\nalso visible\n'


def test_isatty_is_false_so_click_strips_colour_codes():
    assert OutputLog().isatty() is False


def test_click_output_is_captured_as_plain_text(monkeypatch):
    import sys
    import click

    log = OutputLog()
    monkeypatch.setattr(sys, 'stdout', log)

    click.secho('coloured line', fg='red')
    click.echo('plain line')

    texts = [e['text'] for e in log.since(0)['entries']]
    assert texts == ['coloured line', 'plain line']


def test_bytes_are_decoded_as_utf8():
    log = OutputLog()

    log.write('caffè\n'.encode('utf-8'))

    assert [e['text'] for e in log.since(0)['entries']] == ['caffè']


def test_buffer_is_bounded():
    log = OutputLog(max_entries=3)

    for i in range(10):
        log.write(f'line {i}\n')

    texts = [e['text'] for e in log.since(0)['entries']]
    assert texts == ['line 7', 'line 8', 'line 9']
