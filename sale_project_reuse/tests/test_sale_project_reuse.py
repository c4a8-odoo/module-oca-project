# Copyright 2026 glueckkanja AG
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from odoo import Command
from odoo.tests import Form, new_test_user

from odoo.addons.base.tests.common import BaseCommon


class TestSaleProjectReuse(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project = cls.env["project.project"].create(
            {
                "name": "Customer project to reuse",
                "allow_billable": True,
            }
        )
        cls.other_project = cls.env["project.project"].create(
            {
                "name": "Project chosen by hand",
                "allow_billable": True,
            }
        )
        cls.customer = cls.env["res.partner"].create(
            {
                "name": "Test Customer",
                "is_company": True,
            }
        )
        cls.contact = cls.env["res.partner"].create(
            {
                "name": "Test Customer Contact",
                "parent_id": cls.customer.id,
            }
        )
        uom_hour = cls.env.ref("uom.product_uom_hour")
        cls.product_reuse = cls.env["product.product"].create(
            {
                "name": "Service reusing the customer's project",
                "type": "service",
                "invoice_policy": "order",
                "list_price": 90,
                "uom_id": uom_hour.id,
                "service_tracking": "task_in_project",
                "reuse_project": True,
            }
        )
        cls.product_no_reuse = cls.env["product.product"].create(
            {
                "name": "Service creating its own project",
                "type": "service",
                "invoice_policy": "order",
                "list_price": 90,
                "uom_id": uom_hour.id,
                "service_tracking": "task_in_project",
            }
        )

    def _create_order(self, product, partner=None, project=None, company=None):
        company = company or self.env.company
        order = self.env["sale.order"].create(
            {
                "company_id": company.id,
                "partner_id": (partner or self.contact).id,
                "project_id": project.id if project else False,
                "order_line": [
                    Command.create(
                        {
                            "product_id": product.id,
                            "product_uom_qty": 1,
                            "price_unit": product.list_price,
                        }
                    )
                ],
            }
        )
        return order

    def test_product_form_reuse_project(self):
        with Form(self.env["product.template"]) as product_form:
            product_form.name = "Service"
            product_form.type = "service"
            product_form.service_tracking = "task_in_project"
            product_form.reuse_project = True
            product_form.service_tracking = "no"
            self.assertFalse(
                product_form.reuse_project,
                "Reuse Project must be cleared when it no longer applies",
            )
            # Setting a field that is invisible in the form raises
            with self.assertRaises(AssertionError):
                product_form.reuse_project = True

    def test_onchange_sets_project_from_commercial_partner(self):
        self.customer.reuse_project_id = self.project
        with Form(self.env["sale.order"]) as order_form:
            order_form.partner_id = self.contact
            with order_form.order_line.new() as line_form:
                line_form.product_id = self.product_reuse
            self.assertEqual(
                order_form.project_id,
                self.project,
                "The project of the customer company must be proposed",
            )

    def test_confirm_sets_project_from_commercial_partner(self):
        self.customer.reuse_project_id = self.project
        project_count = self.env["project.project"].search_count([])
        order = self._create_order(self.product_reuse)
        order.action_confirm()
        self.assertEqual(
            order.project_id,
            self.project,
            "The project of the customer company must be reused",
        )
        self.assertEqual(
            self.env["project.project"].search_count([]),
            project_count,
            "No project must be generated when the project of the order is reused",
        )
        self.assertEqual(
            order.order_line.task_id.project_id,
            self.project,
            "The task must be created in the reused project",
        )

    def test_manual_project_kept(self):
        self.customer.reuse_project_id = self.project
        order = self._create_order(self.product_reuse, project=self.other_project)
        order.action_confirm()
        self.assertEqual(
            order.project_id,
            self.other_project,
            "A project set by hand must not be replaced",
        )
        self.assertEqual(
            self.customer.reuse_project_id,
            self.project,
            "The project of the customer must not be replaced",
        )
        self.assertEqual(
            order.order_line.task_id.project_id,
            self.other_project,
            "The task must be created in the project chosen on the order",
        )

    def test_partner_learns_project(self):
        # Salesmen have no write access on the customer
        salesman = new_test_user(
            self.env, login="salesman", groups="sales_team.group_sale_salesman"
        )
        order_form = Form(self.env["sale.order"].with_user(salesman))
        order_form.partner_id = self.contact
        with order_form.order_line.new() as line_form:
            line_form.product_id = self.product_reuse
        order = order_form.save()
        order.action_confirm()
        order = order.sudo()
        self.assertTrue(
            order.project_id,
            "Confirming the order must have generated a project",
        )
        self.assertEqual(
            self.customer.reuse_project_id,
            order.project_id,
            "The project of the order must be remembered on the customer company",
        )
        # A second order for the same customer reuses the remembered project
        project_count = self.env["project.project"].search_count([])
        order_2 = self._create_order(self.product_reuse, partner=self.customer)
        order_2.action_confirm()
        self.assertEqual(
            order_2.project_id,
            order.project_id,
            "The remembered project must be reused by the following orders",
        )
        self.assertEqual(
            self.env["project.project"].search_count([]),
            project_count,
            "The following orders must not generate a project",
        )
        self.assertEqual(
            order_2.order_line.task_id.project_id,
            order.project_id,
            "The task of the following orders must land in the reused project",
        )

    def test_no_reuse_product(self):
        order = self._create_order(self.product_no_reuse, project=self.other_project)
        order.action_confirm()
        self.assertNotEqual(
            order.order_line.project_id,
            self.other_project,
            "Odoo must keep generating a project without a flagged product",
        )
        self.assertFalse(
            self.customer.reuse_project_id,
            "The project must not be remembered without a flagged product",
        )
        self.customer.reuse_project_id = self.project
        order_2 = self._create_order(self.product_no_reuse)
        order_2.action_confirm()
        self.assertNotEqual(
            order_2.project_id,
            self.project,
            "The project of the customer must not be reused without a flagged product",
        )

    def test_customer_change_takes_project_back(self):
        self.customer.reuse_project_id = self.project
        other_customer = self.env["res.partner"].create(
            {"name": "Other Customer", "is_company": True}
        )
        order_form = Form(self.env["sale.order"])
        order_form.partner_id = self.contact
        with order_form.order_line.new() as line_form:
            line_form.product_id = self.product_reuse
        self.assertEqual(order_form.project_id, self.project)
        order_form.partner_id = other_customer
        self.assertFalse(
            order_form.project_id,
            "The project of the previous customer must not be kept",
        )
        order = order_form.save()
        order.action_confirm()
        self.assertEqual(
            other_customer.reuse_project_id,
            order.project_id,
            "The project of the order must be remembered on its customer",
        )
        self.assertNotEqual(
            order.order_line.task_id.project_id,
            self.project,
            "The task must not land in the project of the previous customer",
        )
        # Switching between two customers having a project proposes the right one
        order_form = Form(self.env["sale.order"])
        order_form.partner_id = self.contact
        with order_form.order_line.new() as line_form:
            line_form.product_id = self.product_reuse
        order_form.partner_id = other_customer
        self.assertEqual(
            order_form.project_id,
            other_customer.reuse_project_id,
            "The project of the new customer must be proposed",
        )

    def test_reuse_project_per_company(self):
        company_2 = self.env["res.company"].create({"name": "Second Company"})
        self.env.user.company_ids += company_2
        self.project.company_id = self.env.company
        self.customer.reuse_project_id = self.project
        order = self._create_order(self.product_reuse, company=company_2)
        order.action_confirm()
        self.assertNotEqual(
            order.order_line.task_id.project_id,
            self.project,
            "The task must not land in the project of another company",
        )
        self.assertEqual(
            self.customer.with_company(company_2).reuse_project_id,
            order.project_id,
            "Each company must remember its own project",
        )
        self.assertEqual(
            self.customer.reuse_project_id,
            self.project,
            "The project of the other company must be kept",
        )

    def test_flag_ignored_when_not_applicable(self):
        # A write does not trigger the onchange clearing the flag
        self.product_reuse.write(
            {
                "service_tracking": "task_global_project",
                "project_id": self.other_project.id,
            }
        )
        order = self._create_order(self.product_reuse)
        order.action_confirm()
        self.assertEqual(order.order_line.task_id.project_id, self.other_project)
        self.assertFalse(
            self.customer.reuse_project_id,
            "The global project of a product must not be remembered",
        )
        self.customer.reuse_project_id = self.project
        order_2 = self._create_order(self.product_reuse)
        order_2.action_confirm()
        self.assertEqual(
            order_2.order_line.task_id.project_id,
            self.other_project,
            "The task must still be created in the global project of the product",
        )

    def test_reused_project_keeps_its_company(self):
        self.project.company_id = self.env.company
        self.customer.reuse_project_id = self.project
        self.product_reuse.project_template_id = self.env["project.project"].create(
            {
                "name": "Project template shared between companies",
                "is_template": True,
                "company_id": False,
            }
        )
        order = self._create_order(self.product_reuse)
        order.action_confirm()
        self.assertEqual(order.order_line.task_id.project_id, self.project)
        self.assertEqual(
            self.project.company_id,
            self.env.company,
            "The company of a reused project must not be replaced by the one of "
            "the project template",
        )
