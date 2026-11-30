import io
from hashlib import sha256
from unittest.mock import patch

import odoo.tests
from odoo.tools.translate import StoredTranslations, TranslationImporter
from odoo.exceptions import ValidationError


@odoo.tests.tagged('post_install', '-at_install')
class TestRelatedTranslation(odoo.tests.TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('fr_FR')
        cls.test1 = cls.env['test_translation.related_translation_1'].with_context(lang='en_US').create({
            'name': 'Knife',
            'html': '<p>Knife</p><p>Fork</p><p>Spoon</p>',
        })
        cls.test1.with_context(lang='fr_FR').write({
            'name': 'Couteau',
        })
        cls.test1.update_field_translations('html', {'fr_FR': {
            'Knife': 'Couteau',
            'Fork': 'Fourchette',
            'Spoon': 'Cuiller',
        }})
        cls.test12 = cls.env['test_translation.related_translation_1'].with_context(lang='en_US').create({
            'name': 'Knife 2',
            'html': '<p>Knife 2</p><p>Fork 2</p><p>Spoon 2</p>',
        })
        cls.test12.with_context(lang='fr_FR').write({
            'name': 'Couteau 2',
        })
        cls.test12.update_field_translations('html', {'fr_FR': {
            'Knife 2': 'Couteau 2',
            'Fork 2': 'Fourchette 2',
            'Spoon 2': 'Cuiller 2',
        }})
        cls.test2 = cls.env['test_translation.related_translation_2'].with_context(lang='en_US').create({
            'related_id': cls.test1.id,
        })
        cls.test3 = cls.env['test_translation.related_translation_3'].with_context(lang='en_US').create({
            'related_id': cls.test2.id,
        })

    def test_read(self):
        self.assertEqual(self.test1.with_context(lang='en_US').name, 'Knife')
        self.assertEqual(self.test1.with_context(lang='fr_FR').name, 'Couteau')
        self.assertEqual(self.test2.with_context(lang='en_US').name, 'Knife')
        self.assertEqual(self.test2.with_context(lang='fr_FR').name, 'Couteau')
        self.assertEqual(self.test3.with_context(lang='en_US').name, 'Knife')
        self.assertEqual(self.test3.with_context(lang='fr_FR').name, 'Couteau')

    def test_write_from_ori(self):
        self.test1.with_context(lang='en_US').name = 'New knife'
        self.assertEqual(self.test1.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test1.with_context(lang='fr_FR').name, 'Couteau')
        self.assertEqual(self.test2.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test2.with_context(lang='fr_FR').name, 'Couteau')
        self.assertEqual(self.test3.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test3.with_context(lang='fr_FR').name, 'Couteau')
        self.test1.with_context(lang='fr_FR').name = 'Nouveau couteau'
        self.assertEqual(self.test1.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test1.with_context(lang='fr_FR').name, 'Nouveau couteau')
        self.assertEqual(self.test2.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test2.with_context(lang='fr_FR').name, 'Nouveau couteau')
        self.assertEqual(self.test3.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test3.with_context(lang='fr_FR').name, 'Nouveau couteau')

    def test_write_from_related(self):
        self.test2.with_context(lang='en_US').name = 'New knife'
        self.assertEqual(self.test1.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test1.with_context(lang='fr_FR').name, 'Couteau')
        self.assertEqual(self.test2.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test2.with_context(lang='fr_FR').name, 'Couteau')
        self.assertEqual(self.test3.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test3.with_context(lang='fr_FR').name, 'Couteau')
        self.test3.with_context(lang='fr_FR').name = 'Nouveau couteau'
        self.assertEqual(self.test1.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test1.with_context(lang='fr_FR').name, 'Nouveau couteau')
        self.assertEqual(self.test2.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test2.with_context(lang='fr_FR').name, 'Nouveau couteau')
        self.assertEqual(self.test3.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test3.with_context(lang='fr_FR').name, 'Nouveau couteau')

    def test_translate_from_ori(self):
        self.test1.update_field_translations('name', {'en_US': 'New knife'})
        self.assertEqual(self.test1.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test1.with_context(lang='fr_FR').name, 'Couteau')
        self.assertEqual(self.test2.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test2.with_context(lang='fr_FR').name, 'Couteau')
        self.assertEqual(self.test2.with_context(lang='en_US').computed_name, 'New knife')
        self.assertEqual(self.test2.with_context(lang='fr_FR').computed_name, 'Couteau')
        self.assertEqual(self.test3.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test3.with_context(lang='fr_FR').name, 'Couteau')
        self.test1.update_field_translations('name', {'fr_FR': 'Nouveau couteau'})
        self.assertEqual(self.test1.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test1.with_context(lang='fr_FR').name, 'Nouveau couteau')
        self.assertEqual(self.test2.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test2.with_context(lang='fr_FR').name, 'Nouveau couteau')
        self.assertEqual(self.test2.with_context(lang='en_US').computed_name, 'New knife')
        self.assertEqual(self.test2.with_context(lang='fr_FR').computed_name, 'Nouveau couteau')
        self.assertEqual(self.test3.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test3.with_context(lang='fr_FR').name, 'Nouveau couteau')

    def test_translate_from_related(self):
        self.test2.update_field_translations('name', {'en_US': 'New knife'})
        self.assertEqual(self.test1.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test1.with_context(lang='fr_FR').name, 'Couteau')
        self.assertEqual(self.test2.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test2.with_context(lang='fr_FR').name, 'Couteau')
        self.assertEqual(self.test2.with_context(lang='en_US').computed_name, 'New knife')
        self.assertEqual(self.test2.with_context(lang='fr_FR').computed_name, 'Couteau')
        self.assertEqual(self.test3.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test3.with_context(lang='fr_FR').name, 'Couteau')
        self.test3.update_field_translations('name', {'fr_FR': 'Nouveau couteau'})
        self.assertEqual(self.test1.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test1.with_context(lang='fr_FR').name, 'Nouveau couteau')
        self.assertEqual(self.test2.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test2.with_context(lang='fr_FR').name, 'Nouveau couteau')
        self.assertEqual(self.test2.with_context(lang='en_US').computed_name, 'New knife')
        self.assertEqual(self.test2.with_context(lang='fr_FR').computed_name, 'Nouveau couteau')
        self.assertEqual(self.test3.with_context(lang='en_US').name, 'New knife')
        self.assertEqual(self.test3.with_context(lang='fr_FR').name, 'Nouveau couteau')

    def test_import_from_po(self):
        self.assertEqual(self.test2.with_context(lang='fr_FR').name, 'Couteau')
        test1_xml_id = self.test1.export_data(['id']).get('datas')[0][0]
        po_string = '''
                #. module: test_translation
                #: model:test_translation.related_translation_1,name:%s
                msgid "Knife"
                msgstr "Nouveau couteau"
                ''' % test1_xml_id
        with io.BytesIO(bytes(po_string, encoding='utf-8')) as f:
            f.name = 'dummy'
            translation_importer = TranslationImporter(self.env.cr, verbose=True)
            translation_importer.load(f, 'po', 'fr_FR')
            translation_importer.save(overwrite=True)
        self.assertEqual(self.test2.with_context(lang='fr_FR').name, 'Nouveau couteau')

    def test_write_from_ori_term(self):
        self.test1.with_context(lang='fr_FR').html = '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>'
        self.assertEqual(self.test1.with_context(lang='en_US').html, '<p>Nouveau couteau</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test1.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US').html, '<p>Nouveau couteau</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test3.with_context(lang='en_US').html, '<p>Nouveau couteau</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test3.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')

    def test_delay_write_from_ori_term(self):
        self.test1.with_context(lang='fr_FR', delay_translations=True).html = '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>'
        self.assertEqual(self.test1.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test1.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test3.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test3.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')

        self.assertEqual(self.test1.with_context(lang='en_US', check_translations=True).html, '<p>Nouveau couteau</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test1.with_context(lang='fr_FR', check_translations=True).html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US', check_translations=True).html, '<p>Nouveau couteau</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR', check_translations=True).html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test3.with_context(lang='en_US', check_translations=True).html, '<p>Nouveau couteau</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test3.with_context(lang='fr_FR', check_translations=True).html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')

    def test_translate_from_ori_term(self):
        self.assertEqual(self.test1.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test1.with_context(lang='fr_FR').html, '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR').html, '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US').computed_html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR').computed_html, '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test3.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test3.with_context(lang='fr_FR').html, '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.test1.update_field_translations('html', {'fr_FR': {'Knife': 'Nouveau couteau'}})
        self.assertEqual(self.test1.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test1.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US').computed_html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR').computed_html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test3.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test3.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')

    def test_write_from_related_term(self):
        self.test3.with_context(lang='fr_FR').html = '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>'
        self.assertEqual(self.test1.with_context(lang='en_US').html, '<p>Nouveau couteau</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test1.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US').html, '<p>Nouveau couteau</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test3.with_context(lang='en_US').html, '<p>Nouveau couteau</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test3.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')

    def test_write_from_related_term_more(self):
        # same as above, but making sure that the related field's cache is invalidated
        self.assertEqual(self.test1.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test1.with_context(lang='fr_FR').html, '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR').html, '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.test2.with_context(lang='fr_FR').html = '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>'
        self.assertEqual(self.test1.with_context(lang='en_US').html, '<p>Nouveau couteau</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test1.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US').html, '<p>Nouveau couteau</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')

    def test_delay_write_from_related_term(self):
        self.test3.with_context(lang='fr_FR', delay_translations=True).html = '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>'
        self.assertEqual(self.test1.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test1.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test3.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test3.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')

        self.assertEqual(self.test1.with_context(lang='en_US', check_translations=True).html, '<p>Nouveau couteau</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test1.with_context(lang='fr_FR', check_translations=True).html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US', check_translations=True).html, '<p>Nouveau couteau</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR', check_translations=True).html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test3.with_context(lang='en_US', check_translations=True).html, '<p>Nouveau couteau</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test3.with_context(lang='fr_FR', check_translations=True).html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')

    def test_translate_from_related_term(self):
        self.assertEqual(self.test1.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test1.with_context(lang='fr_FR').html, '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR').html, '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US').computed_html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR').computed_html, '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test3.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test3.with_context(lang='fr_FR').html, '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.test3.update_field_translations('html', {'fr_FR': {'Knife': 'Nouveau couteau'}})
        self.assertEqual(self.test1.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test1.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test2.with_context(lang='en_US').computed_html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test2.with_context(lang='fr_FR').computed_html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(self.test3.with_context(lang='en_US').html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(self.test3.with_context(lang='fr_FR').html, '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>')

    def test_translate_change_many2one(self):
        self.assertEqual(self.test2.with_context(lang='en_US').name, 'Knife')
        self.assertEqual(self.test2.with_context(lang='fr_FR').name, 'Couteau')
        self.test2.with_context(lang='fr_FR').related_id = self.test12
        self.assertEqual(self.test2.with_context(lang='en_US').name, 'Knife 2')
        self.assertEqual(self.test2.with_context(lang='fr_FR').name, 'Couteau 2')
        self.assertEqual(self.test3.with_context(lang='en_US').html, '<p>Knife 2</p><p>Fork 2</p><p>Spoon 2</p>')
        self.assertEqual(self.test3.with_context(lang='fr_FR').html, '<p>Couteau 2</p><p>Fourchette 2</p><p>Cuiller 2</p>')
        self.test2.invalidate_recordset()
        self.assertEqual(self.test2.with_context(lang='en_US').name, 'Knife 2')
        self.assertEqual(self.test2.with_context(lang='fr_FR').name, 'Couteau 2')
        self.assertEqual(self.test3.with_context(lang='en_US').html, '<p>Knife 2</p><p>Fork 2</p><p>Spoon 2</p>')
        self.assertEqual(self.test3.with_context(lang='fr_FR').html, '<p>Couteau 2</p><p>Fourchette 2</p><p>Cuiller 2</p>')

    def test_translate_mapped(self):
        self.assertEqual(self.test2.with_context(lang='en_US').mapped('name'), ['Knife'])
        self.test1.with_context(lang='en_US').name = 'New knife'
        self.assertEqual(self.test1.with_context(lang='en_US').mapped('name'), ['New knife'])
        self.assertEqual(self.test1.with_context(lang='fr_FR').mapped('name'), ['Couteau'])
        self.assertEqual(self.test2.with_context(lang='en_US').mapped('name'), ['New knife'])
        self.assertEqual(self.test2.with_context(lang='en_US').mapped('related_id.name'), ['New knife'])
        self.assertEqual(self.test2.with_context(lang='fr_FR').mapped('name'), ['Couteau'])
        self.assertEqual(self.test2.with_context(lang='fr_FR').mapped('related_id.name'), ['Couteau'])
        self.assertEqual(self.test3.with_context(lang='en_US').mapped('name'), ['New knife'])
        self.assertEqual(self.test3.with_context(lang='fr_FR').mapped('related_id.name'), ['Couteau'])
        self.assertEqual(self.test3.with_context(lang='fr_FR').mapped('name'), ['Couteau'])
        self.assertEqual(self.test3.with_context(lang='fr_FR').mapped('related_id.name'), ['Couteau'])
        self.test1.with_context(lang='fr_FR').name = 'Nouveau couteau'
        self.assertEqual(self.test1.with_context(lang='en_US').mapped('name'), ['New knife'])
        self.assertEqual(self.test1.with_context(lang='fr_FR').mapped('name'), ['Nouveau couteau'])
        self.assertEqual(self.test2.with_context(lang='en_US').mapped('name'), ['New knife'])
        self.assertEqual(self.test2.with_context(lang='en_US').mapped('related_id.name'), ['New knife'])
        self.assertEqual(self.test2.with_context(lang='fr_FR').mapped('name'), ['Nouveau couteau'])
        self.assertEqual(self.test2.with_context(lang='fr_FR').mapped('related_id.name'), ['Nouveau couteau'])
        self.assertEqual(self.test3.with_context(lang='en_US').mapped('name'), ['New knife'])
        self.assertEqual(self.test3.with_context(lang='en_US').mapped('related_id.name'), ['New knife'])
        self.assertEqual(self.test3.with_context(lang='fr_FR').mapped('name'), ['Nouveau couteau'])
        self.assertEqual(self.test3.with_context(lang='fr_FR').mapped('related_id.name'), ['Nouveau couteau'])

    def test_new_records(self):
        self.env['res.lang']._activate_lang('nl_NL')
        model = self.env['test_translation.related_translation_1']

        # The value in env lang should persist after reading the second lang value
        record_en = model.new({'name': 'en'})
        record_fr = record_en.with_context(lang='fr_FR')
        record_nl = record_fr.with_context(lang='nl_NL')
        self.assertEqual(record_fr.name, 'en')
        self.assertEqual(record_en.name, 'en')

        record_fr.name = 'fr'
        self.assertEqual(record_en.name, 'en')
        self.assertEqual(record_fr.name, 'fr')
        self.assertEqual(record_nl.name, 'en')

        # The value in second lang should persist after reading the env lang value
        record_fr = model.with_context(lang='fr_FR').new({'name': 'fr'})
        record_en = record_fr.with_context(lang=None)
        record_nl = record_fr.with_context(lang='nl_NL')
        self.assertEqual(record_en.name, 'fr')
        self.assertEqual(record_nl.name, 'fr')
        self.assertEqual(record_fr.name, 'fr')

        # get() on a third language should fallback to the value in en_US that was set by default
        record_fr = model.with_context(lang='fr_FR').new({'name': 'fr'})
        record_en = record_fr.with_context(lang=None)
        record_nl = record_fr.with_context(lang='nl_NL')
        self.assertEqual(record_nl.name, 'fr')
        self.assertEqual(record_fr.name, 'fr')
        self.assertEqual(record_en.name, 'fr')

        # _update_cache should not nullify the values in other langs
        record_en = model.new({'name': 'en'})
        record_fr = record_en.with_context(lang='fr_FR')
        record_fr._update_cache({'name': 'fr'}, validate=False)
        self.assertEqual(record_en.name, 'en')
        self.assertEqual(record_fr.name, 'fr')

        # update should not nullify the values in other langs
        record_en = model.new({'name': 'en'})
        record_fr = record_en.with_context(lang='fr_FR')
        record_fr.name = 'fr'
        self.assertEqual(record_en.name, 'en')
        self.assertEqual(record_fr.name, 'fr')

        # check with computed field
        child_en = self.env['test_translation.related_translation_2'].new({'related_id': record_en.id})
        child_fr = child_en.with_context(lang='fr_FR')
        self.assertEqual(child_fr.name, 'fr')
        self.assertEqual(child_en.name, 'en')
        self.assertEqual(child_fr.computed_name, 'fr')
        self.assertEqual(child_en.computed_name, 'en')

        record_real = self.env['test_translation.related_translation_1'].create({'name': 'en'})
        record_real.with_context(lang='fr_FR').name = 'fr'
        result = self.env['test_translation.related_translation_2'].with_context(lang='fr_FR').onchange({
            'name': 'new fr',  # updated from 'fr' to 'new fr'
            'related_id': record_real.id,
            'computed_name': 'fr',
            'name_en': 'en',
        }, ['name'], child_en._get_fields_spec())
        self.assertEqual(result['value'], {})

    def test_new_records_html(self):
        model = self.env['test_translation.related_translation_1']

        record_en = model.create({'html': '<p>Knife</p><p>Fork</p><p>Spoon</p>'})
        record_fr = record_en.with_context(lang='fr_FR')
        record_fr.html = '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>'
        # expected behavior since the user `write` instead of `update_field_translations`
        self.assertEqual(record_en.html, '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>')
        self.assertEqual(record_fr.html, '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>')

        record_en = model.new({'html': '<p>Knife</p><p>Fork</p><p>Spoon</p>'})
        record_fr = record_en.with_context(lang='fr_FR')
        record_fr.html = '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>'
        # inconsistent behavior but usually users don't care or may even be happy about it
        self.assertEqual(record_en.html, '<p>Knife</p><p>Fork</p><p>Spoon</p>')
        self.assertEqual(record_fr.html, '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>')

    def test_edit_translations_related_html(self):
        """Related Html fields must not nest edit_translations spans, and must keep branding attrs."""
        terms_en = ('Knife', 'Fork', 'Spoon')
        terms_fr = ('Couteau', 'Fourchette', 'Cuiller')
        expected = ''.join(
            '<p>'
                '<span '
                    'data-oe-model="test_translation.related_translation_1" '
                    f'data-oe-id="{self.test1.id}" '
                    'data-oe-field="html" '
                    'data-oe-translation-state="translated" '
                    f'data-oe-translation-source-sha="{sha256(term_en.encode()).hexdigest()}"'
                '>'
                    f'{term_fr}'
                '</span>'
            '</p>'
            for term_en, term_fr in zip(terms_en, terms_fr)
        )
        ctx = {'lang': 'fr_FR', 'edit_translations': True}
        stored = self.test1.with_context(**ctx).html
        related = self.test2.with_context(**ctx).html
        related_2hops = self.test3.with_context(**ctx).html

        self.assertEqual(stored, expected)
        self.assertEqual(related, expected)
        self.assertEqual(related_2hops, expected)

    def _check_translation_value(self, record, expected):
        for _ in range(2):
            # first time check cache value
            # second time check refetched/recomputed value
            for field_name, expected_dict in expected.items():
                if not expected_dict:
                    self.assertEqual(record[field_name], False)
                else:
                    for lang, value in expected_dict.items():
                        self.assertEqual(record.with_context(lang=lang)[field_name], value)
            record.invalidate_recordset()

    def test_create_translated_dict(self):
        self.env['res.lang']._activate_lang('nl_NL')
        model = self.env['test_translation.related_translation_1'].with_context(lang='en_US')
        record = model.create({
            'name': {
                'en_US': 'Knife',
                'fr_FR': 'Couteau'
            },
            'html': {
                'en_US': '<p>Knife</p><p>Fork</p><p>Spoon</p>',
                'fr_FR': '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>'
            }
        })

        self._check_translation_value(record, {
            'name': {
                'en_US': 'Knife',
                'fr_FR': 'Couteau',
                'nl_NL': 'Knife',
            },
            'html': {
                'en_US': '<p>Knife</p><p>Fork</p><p>Spoon</p>',
                'fr_FR': '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>',
                'nl_NL': '<p>Knife</p><p>Fork</p><p>Spoon</p>',
            }
        })

    def test_create_related_translated_dict(self):
        self.env['res.lang']._activate_lang('nl_NL')
        model = self.env['test_translation.related_translation_4'].with_context(lang='en_US')
        record = model.create({
            'related_id': self.test1.id,
            'name': {
                'en_US': 'Knife',
                'fr_FR': 'Couteau'
            },
            'html': {
                'en_US': '<p>Knife</p><p>Fork</p><p>Spoon</p>',
                'fr_FR': '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>'
            }
        })

        self._check_translation_value(record, {
            'name': {
                'en_US': 'Knife',
                'fr_FR': 'Couteau',
                'nl_NL': 'Knife',
            },
            'html': {
                'en_US': '<p>Knife</p><p>Fork</p><p>Spoon</p>',
                'fr_FR': '<p>Couteau</p><p>Fourchette</p><p>Cuiller</p>',
                'nl_NL': '<p>Knife</p><p>Fork</p><p>Spoon</p>',
            }
        })

    def test_write_translated_dict(self):
        self.env['res.lang']._activate_lang('nl_NL')

        test1_en = self.test1.with_context(lang='en_US')
        test1_fr = self.test1.with_context(lang='fr_FR')
        test1_nl = test1_fr.with_context(lang='nl_NL')
        test1_en.name = {'fr_FR': 'Couteau 2'}
        test1_en.html = {'fr_FR': '<p>Couteau 2</p><p>Fourchette</p><p>Cuiller</p>'}
        self._check_translation_value(test1_en, {
            'name': {
                'en_US': 'Knife',
                'fr_FR': 'Couteau 2',
                'nl_NL': 'Knife',
            },
            'html': {
                'en_US': '<p>Couteau 2</p><p>Fork</p><p>Spoon</p>',
                'fr_FR': '<p>Couteau 2</p><p>Fourchette</p><p>Cuiller</p>',
                'nl_NL': '<p>Couteau 2</p><p>Fork</p><p>Spoon</p>',
            }
        })

        test1_en.name = {'fr_FR': 'Couteau 3', 'nl_NL': 'Mes 3'}
        test1_en.html = {'fr_FR': '<p>Couteau 3</p><p>Fourchette</p><p>Cuiller</p>', 'nl_NL': '<p>Mes 3</p><p>Vork 3</p><p>Lepel 3</p>'}
        self._check_translation_value(test1_en, {
            'name': {
                'en_US': 'Knife',
                'fr_FR': 'Couteau 3',
                'nl_NL': 'Mes 3',
            },
            'html': {
                # since en_US (test1_env.env.lang) not in the dict, fr_FR as the first key will be the write language
                'en_US': '<p>Couteau 3</p><p>Fork</p><p>Spoon</p>',
                'fr_FR': '<p>Couteau 3</p><p>Fourchette</p><p>Cuiller</p>',
                'nl_NL': '<p>Mes 3</p><p>Vork 3</p><p>Lepel 3</p>',
            }
        })

        test1_en.name = {'en_US': 'Knife4', 'fr_FR': 'Nouveau couteau4'}
        test1_en.html = {'fr_FR': '<p>Couteau 4</p><p>Fourchette</p><p>Cuiller</p>', 'en_US': '<p>Knife 4</p><p>Fork</p><p>Spoon</p>'}
        self._check_translation_value(test1_en, {
            'name': {
                'en_US': 'Knife4',
                'fr_FR': 'Nouveau couteau4',
                'nl_NL': 'Mes 3',
            },
            'html': {
                # since en_US (test1_env.env.lang) is in the dict, it will be the write language
                'en_US': '<p>Knife 4</p><p>Fork</p><p>Spoon</p>',
                'fr_FR': '<p>Couteau 4</p><p>Fourchette</p><p>Cuiller</p>',
                'nl_NL': '<p>Knife 4</p><p>Vork 3</p><p>Lepel 3</p>',
            }
        })
        self.assertEqual(test1_en.name, 'Knife4')
        self.assertEqual(test1_fr.name, 'Nouveau couteau4')
        self.assertEqual(test1_nl.name, 'Mes 3')

    def test_write_translated_dict_illegal_value(self):
        # model translated field
        name_field = self.test1._fields['name']

        with self.assertRaises(ValidationError):
            # some of the languages are not active
            self.test1.name = {'en_US': 'Knife', 'fr_FR': 'Couteau', 'nl_NL': 'Mes 3'}

        with self.assertRaises(ValidationError):
            # some of the languages are not active
            # unlike `self.test1.with_context(lang='nl_NL').name = 'Mes 3'` which will raise UserError
            self.test1.name = {'nl_NL': 'Mes 3'}

        with self.assertRaises(ValidationError):
            # some of the translations are False
            self.test1.name = {'en_US': 'Knife', 'fr_FR': False}

        # write empty dict means write nothing
        self.assertNotIn(self.test1.id, self.env.transaction.field_dirty[name_field])
        self.test1.name = {}
        self.assertNotIn(self.test1.id, self.env.transaction.field_dirty[name_field])

        # model terms translated field
        html_field = self.test1._fields['html']

        with self.assertRaises(ValidationError):
            # <p> is not consistent with <a>
            self.test1.html = {'en_US': '<p>Knife 2</p><p>Fork</p><p>Spoon</p>', 'fr_FR': '<a>Couteau 2</a><p>Fourchette</p><p>Cuiller</p>'}

        with self.assertRaises(ValidationError):
            # inconsistent term numbers (2 vs 3)
            self.test1.html = {'en_US': '<p>Knife 3</p><p>Fork</p><p>Spoon</p>', 'fr_FR': '<p></p><p>Fourchette</p><p>Cuiller</p>'}

        with self.assertRaises(ValidationError):
            # some of the languages are not active
            self.test1.html = {'en_US': '<p>Knife</p>', 'fr_FR': '<p>Couteau</p>', 'nl_NL': '<p>Mes</p>'}

        with self.assertRaises(ValidationError):
            # some of the languages are technical languages
            self.test1.html = {'en_US': '<p>Knife</p><p>Fork</p><p>Spoon</p>', '_en_US': '<p>Knife</p>'}

        with self.assertRaises(ValidationError):
            # unlike `self.test1.with_context(lang='nl_NL').html = '<p>Mes</p>'` which will raise UserError
            self.test1.html = {'nl_NL': '<p>Mes</p>'}

        with self.assertRaises(ValidationError):
            # some of the translations are False
            self.test1.html = {'en_US': '<p>Knife</p>', 'fr_FR': False}

        # write empty dict means write nothing
        self.assertNotIn(self.test1.id, self.env.transaction.field_dirty[html_field])
        self.test1.html = {}
        self.assertNotIn(self.test1.id, self.env.transaction.field_dirty[html_field])

    def test_write_translated_dict_translate_count(self):
        self.env['res.lang']._activate_lang('nl_NL')
        test1_en = self.test1.with_context(lang='en_US')
        test1_en.update_field_translations('html', {'nl_NL': {'Fork': 'Vork', 'Spoon': 'Lepel'}})
        html_field = test1_en._fields['html']

        with patch.object(html_field, 'translate', wraps=html_field.translate) as mock_translate:
            test1_en.html = {
                'fr_FR': '<p>Couteau 2</p><p>Fourchette 2</p><p>Cuiller 2</p>',  # write fr_FR only for term translations
                'en_US': '<p>Knife</p><p>Fork</p><p>Spoon</p>',  # en_US (env.lang) ISN'T changed
            }
            # translate is called 2 times
            # * 2 times for new en_US and new fr_FR values to check html consistency
            self.assertEqual(mock_translate.call_count, 2)

        self._check_translation_value(test1_en, {
            'html': {
                'en_US': '<p>Knife</p><p>Fork</p><p>Spoon</p>',
                'fr_FR': '<p>Couteau 2</p><p>Fourchette 2</p><p>Cuiller 2</p>',
                'nl_NL': '<p>Knife</p><p>Vork</p><p>Lepel</p>',
            }
        })

        with patch.object(html_field, 'translate', wraps=html_field.translate) as mock_translate:
            test1_en.html = {
                'fr_FR': '<p>Couteau 3</p><p>Fourchette 3</p><p>Cuiller</p>',  # write fr_FR only for term translations
                'en_US': '<p>Knife 3</p><p>Fork 3</p><p>Spoon</p>',  # en_US (env.lang) IS changed
            }
            # translate is called 5 times:
            # * 2 times for new en_US and new fr_FR values to check html consistency
            # * 2 times for old en_US and old nl_NL values to build the old term translation mapping
            # * 1 time to use old term mapping to translate the new en_US value to the new nl_NL value
            self.assertEqual(mock_translate.call_count, 5)

        self._check_translation_value(test1_en, {
            'html': {
                'en_US': '<p>Knife 3</p><p>Fork 3</p><p>Spoon</p>',
                'fr_FR': '<p>Couteau 3</p><p>Fourchette 3</p><p>Cuiller</p>',
                # nl_NL loses some term translations, because 'Knife 3' and 'Fork 3' in en_US are treated as new terms
                'nl_NL': '<p>Knife 3</p><p>Fork 3</p><p>Lepel</p>',
            }
        })

    def test_write_translated_dict_relation(self):
        self.env['res.lang']._activate_lang('nl_NL')
        test1_en = self.test1.with_context(lang='en_US')
        test1_en.name = {'en_US': 'New knife', 'fr_FR': 'Nouveau couteau'}
        test1_en.html = {'en_US': '<p>New knife</p><p>Fork</p><p>Spoon</p>', 'fr_FR': '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>'}

        expected_name_dict = {
            'en_US': 'New knife',
            'fr_FR': 'Nouveau couteau',
            'nl_NL': 'New knife',
        }
        expected_html_dict = {
            'en_US': '<p>New knife</p><p>Fork</p><p>Spoon</p>',
            'fr_FR': '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>',
            'nl_NL': '<p>New knife</p><p>Fork</p><p>Spoon</p>',
        }

        self._check_translation_value(test1_en, {
            'name': expected_name_dict,
            'html': expected_html_dict,
        })

        test2_en = self.test2.with_context(lang='en_US')
        # non-store related fields
        self._check_translation_value(test2_en, {
            'name': expected_name_dict,
            'html': expected_html_dict,
        })

    def test_write_stored_translations_from_related(self):
        self.env['res.lang']._activate_lang('nl_NL')
        test2 = self.test2.with_context(lang='en_US')
        test3 = self.test3.with_context(lang='en_US')

        # Seed an extra language that StoredTranslations replace must drop.
        self.test1.update_field_translations('name', {'nl_NL': 'Mes'})
        self.test1.update_field_translations('html', {'nl_NL': {
            'Knife': 'Mes',
            'Fork': 'Vork',
            'Spoon': 'Lepel',
        }})

        test2.name = StoredTranslations({
            'en_US': 'New knife',
            'fr_FR': 'Nouveau couteau',
        })
        test3.html = StoredTranslations({
            'en_US': '<p>New knife</p><p>Fork</p><p>Spoon</p>',
            'fr_FR': '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>',
        })

        expected_name = {
            'en_US': 'New knife',
            'fr_FR': 'Nouveau couteau',
            # nl_NL was dropped by the StoredTranslations replace
            'nl_NL': 'New knife',
        }
        expected_html = {
            'en_US': '<p>New knife</p><p>Fork</p><p>Spoon</p>',
            'fr_FR': '<p>Nouveau couteau</p><p>Fourchette</p><p>Cuiller</p>',
            'nl_NL': '<p>New knife</p><p>Fork</p><p>Spoon</p>',
        }
        self._check_translation_value(self.test1, {
            'name': expected_name,
            'html': expected_html,
        })
        self._check_translation_value(test2, {
            'name': expected_name,
            'html': expected_html,
        })
        self._check_translation_value(test3, {
            'name': expected_name,
            'html': expected_html,
        })
        expected_stored_name = {'en_US': 'New knife', 'fr_FR': 'Nouveau couteau'}
        self.assertEqual(self.test1._get_stored_translations('name'), expected_stored_name)

    def test_create_related_stored_translations(self):
        self.env['res.lang']._activate_lang('nl_NL')
        model = self.env['test_translation.related_translation_2'].with_context(lang='en_US')
        record = model.create({
            'related_id': self.test1.id,
            'name': StoredTranslations({
                'en_US': 'Fork',
                'fr_FR': 'Fourchette',
            }),
            'html': StoredTranslations({
                'en_US': '<p>Fork</p><p>Spoon</p>',
                'fr_FR': '<p>Fourchette</p><p>Cuiller</p>',
            }),
        })

        expected = {
            'name': {
                'en_US': 'Fork',
                'fr_FR': 'Fourchette',
                'nl_NL': 'Fork',
            },
            'html': {
                'en_US': '<p>Fork</p><p>Spoon</p>',
                'fr_FR': '<p>Fourchette</p><p>Cuiller</p>',
                'nl_NL': '<p>Fork</p><p>Spoon</p>',
            },
        }
        self._check_translation_value(record, expected)
        self._check_translation_value(self.test1, expected)
        self.assertEqual(
            self.test1._get_stored_translations('name'),
            {'en_US': 'Fork', 'fr_FR': 'Fourchette'},
        )

    def test_create_related_translated_dict_non_inherited(self):
        """Plain dict create on non-inherited related fields must keep all langs."""
        self.env['res.lang']._activate_lang('nl_NL')
        model = self.env['test_translation.related_translation_2'].with_context(lang='en_US')
        record = model.create({
            'related_id': self.test1.id,
            'name': {
                'en_US': 'Spoon',
                'fr_FR': 'Cuiller',
            },
            'html': {
                'en_US': '<p>Spoon</p>',
                'fr_FR': '<p>Cuiller</p>',
            },
        })

        expected = {
            'name': {
                'en_US': 'Spoon',
                'fr_FR': 'Cuiller',
                'nl_NL': 'Spoon',
            },
            'html': {
                'en_US': '<p>Spoon</p>',
                'fr_FR': '<p>Cuiller</p>',
                'nl_NL': '<p>Spoon</p>',
            },
        }
        self._check_translation_value(record, expected)
        self._check_translation_value(self.test1, expected)

    def test_create_inherited_stored_translations(self):
        self.env['res.lang']._activate_lang('nl_NL')
        model = self.env['test_translation.related_translation_4'].with_context(lang='en_US')
        record = model.create({
            'name': StoredTranslations({
                'en_US': 'Plate',
                'fr_FR': 'Assiette',
            }),
            'html': StoredTranslations({
                'en_US': '<p>Plate</p>',
                'fr_FR': '<p>Assiette</p>',
            }),
        })

        expected = {
            'name': {
                'en_US': 'Plate',
                'fr_FR': 'Assiette',
                'nl_NL': 'Plate',
            },
            'html': {
                'en_US': '<p>Plate</p>',
                'fr_FR': '<p>Assiette</p>',
                'nl_NL': '<p>Plate</p>',
            },
        }
        self._check_translation_value(record, expected)
        self._check_translation_value(record.related_id, expected)

    def test_write_translated_dict_partial_langs_from_related(self):
        # Writing a dict of translations that does not contain the current
        # language through a non-stored related field must only update the
        # given languages on the target, and keep the other ones.
        self.env['res.lang']._activate_lang('nl_NL')
        test2_en = self.test2.with_context(lang='en_US')
        test2_en.name = {'fr_FR': 'Couteau 3', 'nl_NL': 'Mes 3'}

        expected_name = {
            'en_US': 'Knife',
            'fr_FR': 'Couteau 3',
            'nl_NL': 'Mes 3',
        }
        self._check_translation_value(self.test1, {'name': expected_name})
        self._check_translation_value(test2_en, {'name': expected_name})
