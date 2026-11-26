import unittest

import orders_page
import status_machine


class OrdersPageDuplicateStatusTests(unittest.TestCase):
    def test_portal_duplicate_status_is_not_counted_as_new(self):
        self.assertEqual(orders_page._канон_заказа('dublicate', '', {}), 'duplicate')

    def test_needinfo_is_waiting_not_new(self):
        self.assertEqual(orders_page._канон_заказа('needinfo', '', {}), 'waiting')

    def test_dispatched_status_is_projected_as_responded(self):
        self.assertEqual(orders_page._канон_заказа('dispatched', '', {'verdict': 'ready'}), 'responded')

    def test_duplicate_wins_over_stale_pass2_verdict(self):
        self.assertEqual(orders_page._канон_заказа('duplicate', '', {'verdict': 'ready'}), 'duplicate')

    def test_freelance_ru_order_has_canonical_detail_link(self):
        self.assertEqual(orders_page._ссылка_по_бирже('freelance_ru','FR-15628'),
                         'https://freelance.ru/task/view/15628')

    def test_profi_ru_order_has_canonical_detail_link(self):
        self.assertEqual(orders_page._ссылка_по_бирже('profi_ru','PR-96051339'),
                         'https://profi.ru/backoffice/n.php?o=96051339')

    def test_exchange_labels_show_full_operator_names(self):
        self.assertEqual(orders_page.БИРЖИ['profi_ru'],'Profi.ru')
        self.assertEqual(orders_page.БИРЖИ['freelance_ru'],'Freelance.ru')
        self.assertEqual(orders_page.БИРЖИ['workzilla'],'Workzilla')

    def test_dispatched_status_maps_to_waiting_in_global_canonical_view(self):
        self.assertEqual(status_machine.нормализовать('dispatched'), 'waiting')

    def test_global_order_status_machine_closes_duplicate_rows(self):
        self.assertEqual(status_machine.нормализовать('dublicate'), 'closed')
        self.assertEqual(status_machine.нормализовать('duplicate'), 'closed')


if __name__ == '__main__':
    unittest.main()
