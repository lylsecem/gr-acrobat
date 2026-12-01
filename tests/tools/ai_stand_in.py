# A stand-in for the AI services in the tests: answers Claude's Messages API (/v1/messages) and an OpenAI-style chat
# interface (/v1/chat/completions) on 127.0.0.1, records each request, and answers with a fixed text. Key "bad" is
# turned away as a wrong key. serve() → (base URL, server, list of requests received)
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ANSWER = 'ทดสอบการอ่านข้อความ AI'


def serve():
    got = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get('content-length', 0))) or b'{}')
            key = self.headers.get('x-api-key') or (self.headers.get('authorization') or '').replace('Bearer ', '')
            got.append({'path': self.path, 'key': key, 'body': body, 'beta': self.headers.get('anthropic-beta')})
            if key == 'bad':
                return self.answer(401, {'type': 'error', 'error': {'type': 'authentication_error', 'message': 'invalid x-api-key'}})
            if '/chat/completions' in self.path:
                return self.answer(200, {'id': 'c1', 'object': 'chat.completion', 'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': ANSWER}, 'finish_reason': 'stop'}]})
            if '/v1/messages' in self.path:
                return self.answer(200, {'id': 'msg_1', 'type': 'message', 'role': 'assistant', 'model': body.get('model'),
                                         'content': [{'type': 'text', 'text': ANSWER}], 'stop_reason': 'end_turn', 'stop_sequence': None,
                                         'usage': {'input_tokens': 10, 'output_tokens': 5}})
            self.answer(404, {'error': {'message': 'no such path'}})

        def answer(self, status, obj):
            data = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header('content-type', 'application/json')
            self.send_header('content-length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{server.server_address[1]}', server, got
