"""TDD: песочница показывает вложения заказа (имя, расширение, размер)."""
import unittest

import reply_test_page


class TestSandboxAttachments(unittest.TestCase):
    def test_attachment_block_helper(self):
        files = [
            {'name': 'Лого варианты.ai', 'size': 3524474,
             'mime_type': 'application/postscript'},
            {'name': 'теоретическая механика.pdf', 'size': 98000},
        ]
        block = reply_test_page.attachments_block(files)
        self.assertIn('Лого варианты.ai', block)
        self.assertIn('.ai', block)
        self.assertIn('3.36', block)
        self.assertIn('.pdf', block)

    def test_task_text_includes_attachments(self):
        order = {'title': 'Доработать логотип', 'description': 'Убрать крылья',
                 'attachments': [{'name': 'logo.ai', 'size': 1024}]}
        task = reply_test_page.task_text(order)
        self.assertIn('Убрать крылья', task)
        self.assertIn('Вложения:', task)
        self.assertIn('logo.ai', task)

    def test_real_orders_have_attachment_field(self):
        for o in reply_test_page.recent_orders(20):
            self.assertIn('attachments', o)


if __name__ == '__main__':
    unittest.main()
