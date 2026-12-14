# Copyright 2026 glueckkanja AG
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from odoo import api, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _get_reuse_project_partner(self):
        """Customer holding the project to reuse, in the company of the order."""
        self.ensure_one()
        return self.partner_id.commercial_partner_id.with_company(self.company_id)

    def _apply_reuse_project(self):
        """Set the customer's project on the order, without overwriting."""
        self.ensure_one()
        if self.project_id or not self.order_line._get_reuse_project_lines():
            return
        self.project_id = self._get_reuse_project_partner().reuse_project_id

    def _reset_reuse_project(self):
        """Take back a project which is the project to reuse of another customer."""
        self.ensure_one()
        partner = self._get_reuse_project_partner()
        if (
            not self.project_id
            or self.project_id == partner.reuse_project_id
            or not self.order_line._get_reuse_project_lines()
        ):
            return
        if partner.search_count(
            [("reuse_project_id", "in", self.project_id.ids)], limit=1
        ):
            self.project_id = False

    def _remember_reuse_project(self):
        """Store the project of the order as the customer's project to reuse."""
        self.ensure_one()
        partner = self._get_reuse_project_partner()
        if (
            partner.reuse_project_id
            or not self.project_id
            or not self.order_line._get_reuse_project_lines()
        ):
            return
        project_company = self.project_id.sudo().company_id
        if project_company and project_company != self.company_id:
            return
        # Salesmen may not have write access on the customer
        partner.sudo().reuse_project_id = self.project_id

    @api.onchange("order_line")
    def _onchange_order_line_reuse_project(self):
        self._apply_reuse_project()

    @api.onchange("partner_id")
    def _onchange_partner_id_reuse_project(self):
        """Propose the project of the new customer instead of the previous one."""
        self._reset_reuse_project()
        self._apply_reuse_project()

    def _action_confirm(self):
        """Reuse the customer's project, or remember the one of this order."""
        reused_project_companies = {}
        for order in self:
            order._apply_reuse_project()
            if order.project_id and order.order_line._get_reuse_project_lines():
                project = order.project_id.sudo()
                reused_project_companies[project] = project.company_id
        res = super()._action_confirm()
        # Odoo sets the company of the project template of a product on the only
        # project of an order: a reused project is not generated from it
        for project, company in reused_project_companies.items():
            if project.company_id != company:
                project.company_id = company
        for order in self:
            order._remember_reuse_project()
        return res
