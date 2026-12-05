# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.exceptions import UserError, ValidationError

L10N_IN_B2C_NUMBER_LENGTH = 16
L10N_IN_B2C_SEQUENCE_CODE = 'l10n_in_pos.b2c_invoice'
L10N_IN_B2C_YEAR_PLACEHOLDERS = ('%(year)s', '%(y)s', '%(range_year)s', '%(range_y)s')


class IrSequence(models.Model):
    _inherit = 'ir.sequence'

    @api.constrains('code', 'prefix', 'suffix', 'padding')
    def _check_l10n_in_b2c_sequence(self):
        b2c_sequences = self.filtered(lambda seq: seq.code == L10N_IN_B2C_SEQUENCE_CODE)
        if not b2c_sequences:
            return
        for sequence in b2c_sequences:
            if not any(placeholder in (sequence.prefix or '') for placeholder in L10N_IN_B2C_YEAR_PLACEHOLDERS):
                raise ValidationError(self.env._(
                    'The prefix of %(sequence)s must contain the year, e.g. %%(y)s, as its numbers restart every year.',
                    sequence=sequence.name,
                ))
            padding = self._l10n_in_get_b2c_padding(sequence.prefix, sequence.suffix)
            if sequence.padding != padding:
                raise ValidationError(self.env._(
                    'GST invoice numbers must be %(length)s characters long: set the Sequence Size of %(sequence)s to %(padding)s.',
                    length=L10N_IN_B2C_NUMBER_LENGTH, sequence=sequence.name, padding=padding,
                ))
        for config in self.env['pos.config']._l10n_in_search_by_b2c_sequences(b2c_sequences.ids):
            if config.l10n_in_b2c_sequence_id.prefix == config.l10n_in_b2c_refund_sequence_id.prefix:
                raise ValidationError(self.env._(
                    'The B2C invoice and refund invoice sequences of %(config)s must have different prefixes.',
                    config=config.name,
                ))
            config_id = f'{config.id:02d}'
            if any(config_id not in seq.prefix for seq in config.l10n_in_b2c_sequence_id | config.l10n_in_b2c_refund_sequence_id):
                raise ValidationError(self.env._(
                    'The B2C prefixes of %(config)s must contain its ID, e.g. P%%(y)s/%(config_id)s/.',
                    config=config.name, config_id=config_id,
                ))

    def write(self, vals):
        if 'prefix' not in vals and 'suffix' not in vals:
            return super().write(vals)
        b2c_sequences = self.filtered(lambda seq: vals.get('code', seq.code) == L10N_IN_B2C_SEQUENCE_CODE)
        b2c_sequences_by_padding = b2c_sequences.grouped(lambda seq: self._l10n_in_get_b2c_padding(
            vals.get('prefix', seq.prefix), vals.get('suffix', seq.suffix),
        ))
        for padding, sequences in b2c_sequences_by_padding.items():
            super(IrSequence, sequences).write({**vals, 'padding': padding})
        return super(IrSequence, self - b2c_sequences).write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_l10n_in_b2c_sequence(self):
        b2c_sequences = self.filtered(lambda s: s.code == L10N_IN_B2C_SEQUENCE_CODE)
        if not b2c_sequences:
            return
        if configs := self.env['pos.config']._l10n_in_search_by_b2c_sequences(b2c_sequences.ids):
            raise UserError(self.env._(
                'You cannot delete a B2C invoice sequence used by a Point of Sale: %s',
                ', '.join(configs.mapped('name')),
            ))

    @api.model
    def _l10n_in_get_b2c_padding(self, prefix, suffix):
        prefix, suffix = self.new({'prefix': prefix, 'suffix': suffix})._get_prefix_suffix()
        return L10N_IN_B2C_NUMBER_LENGTH - len(prefix + suffix)
