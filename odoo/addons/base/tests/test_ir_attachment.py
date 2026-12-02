# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64
import contextlib
import errno
import hashlib
import io
import os
import re
import stat
import time
import tracemalloc
from unittest import skipUnless
from unittest.mock import patch

from PIL import Image

from odoo.api import SUPERUSER_ID
from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Domain
from odoo.tests import Form, TransactionCase, new_test_user, tagged
from odoo.tools import BinaryBytes, file_open, file_path, mute_logger
from odoo.tools.image import image_apply_opt

from odoo.addons.base.models.ir_attachment import GC_FILE_SUFFIX, IrAttachment
from odoo.addons.base.tests.common import TransactionCaseWithUserDemo

HASH_SPLIT = 2      # FIXME: testing implementations detail is not a good idea


def measure_peak_memory(func):
    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        res = func()
        _, peak = tracemalloc.get_traced_memory()
        return res, peak
    finally:
        tracemalloc.stop()


@tagged('at_install', '-post_install')
class TestIrAttachment(TransactionCaseWithUserDemo):
    def setUp(self):
        super().setUp()
        self.Attachment = self.env['ir.attachment']
        self.filestore = self.Attachment._filestore()

        # Blob1
        self.blob1 = b'blob1'
        self.blob1_v = BinaryBytes(self.blob1)
        self.blob1_hash = hashlib.sha1(self.blob1).hexdigest()
        self.blob1_fname = self.blob1_hash[:HASH_SPLIT] + '/' + self.blob1_hash

        # Blob2
        self.blob2 = b'blob2'
        self.blob2_v = BinaryBytes(self.blob2)
        self.blob2_b64 = base64.b64encode(self.blob2)

    def assertApproximately(self, value, expectedSize, delta=1):
        value = value.content
        size = len(value) / 1024  # KB

        self.assertAlmostEqual(size, expectedSize, delta=delta)

    def test_01_store_in_db(self):
        # force storing in database
        self.env['ir.config_parameter'].set_str('ir_attachment.location', 'db')

        # 'ir_attachment.location' is undefined test database storage
        a1 = self.Attachment.create({'name': 'a1', 'raw': self.blob1_v})
        self.assertEqual(a1.raw.content, self.blob1)

        self.assertEqual(a1.db_datas.content, self.blob1)

    def test_02_store_on_disk(self):
        a2 = self.Attachment.create({'name': 'a2', 'raw': self.blob1_v})
        self.assertEqual(a2.store_fname, self.blob1_fname)
        self.assertTrue(os.path.isfile(os.path.join(self.filestore, a2.store_fname)))

    def test_03_no_duplication(self):
        a2 = self.Attachment.create({'name': 'a2', 'raw': self.blob1_v})
        a3 = self.Attachment.create({'name': 'a3', 'raw': self.blob1_v})
        self.assertEqual(a3.store_fname, a2.store_fname)

    def test_04_keep_file(self):
        a2 = self.Attachment.create({'name': 'a2', 'raw': self.blob1_v})
        a3 = self.Attachment.create({'name': 'a3', 'raw': self.blob1_v})

        a2_fn = os.path.join(self.filestore, a2.store_fname)

        a3.unlink()
        self.assertTrue(os.path.isfile(a2_fn))

    def test_05_change_data_change_file(self):
        a2 = self.Attachment.create({'name': 'a2', 'raw': self.blob1_v})
        a2_store_fname1 = a2.store_fname
        a2_fn = os.path.join(self.filestore, a2_store_fname1)

        self.assertTrue(os.path.isfile(a2_fn))

        a2.write({'raw': self.blob2})

        a2_store_fname2 = a2.store_fname
        self.assertNotEqual(a2_store_fname1, a2_store_fname2)

        a2_fn = os.path.join(self.filestore, a2_store_fname2)
        self.assertTrue(os.path.isfile(a2_fn))

    def test_06_create_with_reused_values(self):
        vals_list = [
            {'name': 'blob1', 'raw': self.blob1_v},
            {'name': 'blob2', 'raw': self.blob2_v},
        ]

        for _ in range(2):
            attachments = self.Attachment.create(vals_list)
            self.assertEqual(
                [attachment.raw.content for attachment in attachments],
                [self.blob1, self.blob2],
            )

    def test_07_write_mimetype(self):
        """
        Tests the consistency of documents' mimetypes
        """

        Attachment = self.Attachment.with_user(self.user_demo.id)
        a2 = Attachment.create({'name': 'a2', 'raw': self.blob1, 'mimetype': 'image/png'})
        self.assertEqual(a2.mimetype, 'image/png', "the new mimetype should be the one given on write")
        a3 = Attachment.create({'name': 'a3', 'raw': self.blob1, 'mimetype': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'})
        self.assertEqual(a3.mimetype, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', "should preserve office mime type")
        a4 = Attachment.create({'name': 'a4', 'raw': self.blob1, 'mimetype': 'Application/VND.OpenXMLformats-officedocument.wordprocessingml.document'})
        self.assertEqual(a4.mimetype, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', "should preserve office mime type (lowercase)")

    def test_08_neuter_xml_mimetype(self):
        """
        Tests that potentially harmful mimetypes (XML mimetypes that can lead to XSS attacks) are converted to text
        """
        Attachment = self.Attachment.with_user(self.user_demo.id)
        document = Attachment.create({'name': 'document', 'raw': self.blob1})
        document.write({'raw': self.blob1, 'mimetype': 'text/xml'})
        self.assertEqual(document.mimetype, 'text/plain', "XML mimetype should be forced to text")
        document.write({'raw': self.blob1, 'mimetype': 'image/svg+xml'})
        self.assertEqual(document.mimetype, 'text/plain', "SVG mimetype should be forced to text")
        document.write({'raw': self.blob1, 'mimetype': 'text/html'})
        self.assertEqual(document.mimetype, 'text/plain', "HTML mimetype should be forced to text")
        document.write({'raw': self.blob1, 'mimetype': 'application/xhtml+xml'})
        self.assertEqual(document.mimetype, 'text/plain', "XHTML mimetype should be forced to text")

    def test_09_dont_neuter_xml_mimetype_for_admin(self):
        """
        Admin user does not have a mime type filter
        """
        document = self.Attachment.create({'name': 'document', 'raw': self.blob1})
        document.write({'raw': self.blob1, 'mimetype': 'text/xml'})
        self.assertEqual(document.mimetype, 'text/xml', "XML mimetype should not be forced to text, for admin user")

    def test_10_image_autoresize(self):
        Attachment = self.env['ir.attachment']
        img_bin = io.BytesIO()
        dir_path = os.path.dirname(os.path.realpath(__file__))
        with Image.open(os.path.join(dir_path, 'odoo.jpg'), 'r') as logo:
            img = Image.new('RGB', (4000, 2000), '#4169E1')
            img.paste(logo)
            img.save(img_bin, 'JPEG')

        img_bin = image_apply_opt(img, 'JPEG')

        fullsize = 124.99

        ####################################
        ### test create/write on 'raw'
        ####################################

        # reset default ~ delete
        self.env['ir.config_parameter'].search([('key', 'ilike', 'base.image_autoresize%')]).unlink()

        attach = Attachment.with_context(image_no_postprocess=True).create({
            'name': 'image',
            'raw': img_bin,
        })
        self.assertApproximately(attach.raw, fullsize)  # no resize, no compression

        attach = attach.with_context(image_no_postprocess=False)
        attach.raw = img_bin
        self.assertApproximately(attach.raw, 12.06)  # default resize + default compression

        # resize + default quality (80)
        self.env['ir.config_parameter'].set_str('base.image_autoresize_max_px', '1024x768')
        attach.raw = img_bin
        self.assertApproximately(attach.raw, 3.71)

        # resize + no quality
        self.env['ir.config_parameter'].set_int('base.image_autoresize_quality', 0)
        attach.raw = img_bin
        self.assertApproximately(attach.raw, 4.09)

        # resize + quality 50
        self.env['ir.config_parameter'].set_int('base.image_autoresize_quality', 50)
        attach.raw = img_bin
        self.assertApproximately(attach.raw, 3.57)

        # no resize + no quality implicit
        self.env['ir.config_parameter'].set_str('base.image_autoresize_max_px', '0')
        attach.raw = img_bin
        self.assertApproximately(attach.raw, fullsize)

        # no resize of gif
        self.env['ir.config_parameter'].set_str('base.image_autoresize_max_px', '0x0')
        gif_bin = b'GIF89a\x01\x00\x01\x00\x00\xff\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x00;'
        attach.raw = gif_bin
        self.assertEqual(attach.raw.content, gif_bin)

    def test_11_copy(self):
        """
        Copying an attachment preserves the data
        """
        document = self.Attachment.create({'name': 'document', 'raw': self.blob2})
        document2 = document.copy({'name': "document (copy)"})
        self.assertEqual(document2.name, "document (copy)")
        self.assertEqual(document2.raw.content, document.raw.content)
        self.assertEqual(document2.db_datas.content, document.db_datas.content)
        self.assertEqual(document2.store_fname, document.store_fname)
        self.assertEqual(document2.checksum, document.checksum)

        document3 = document.copy({'raw': self.blob1})
        self.assertEqual(document3.raw.content, self.blob1)
        self.assertTrue(self.filestore)  # no data in db but has a store_fname
        self.assertEqual(document3.db_datas.content, b'')
        self.assertEqual(document3.store_fname, self.blob1_fname)
        self.assertEqual(document3.checksum, self.blob1_hash)

    def test_12_gc(self):
        # the data needs to be unique so that no other attachment link
        # the file so that the gc removes it
        unique_blob = os.urandom(16)
        a1 = self.Attachment.create({'name': 'a1', 'raw': unique_blob})
        store_path = os.path.join(self.filestore, a1.store_fname)
        self.assertTrue(os.path.isfile(store_path), 'file exists')
        marker = os.path.join(self.filestore, "checklist", a1.store_fname)
        a1.unlink()
        with self.registry_test_mode(), self.registry.cursor() as cr:
            env = self.Attachment.env(cr=cr)
            self.Attachment.with_env(env)._gc_file_store_unsafe(grace_period=500)
            self.assertTrue(os.path.isfile(store_path), 'file still exists')
            os.utime(marker, (time.time() - 60,) * 2)
            self.Attachment.with_env(env)._gc_file_store_unsafe(grace_period=0)
            self.assertFalse(os.path.isfile(store_path), 'file removed')
            self.assertFalse(os.path.exists(store_path + GC_FILE_SUFFIX), 'GC payload remains')
            self.assertFalse(os.path.exists(marker + GC_FILE_SUFFIX), 'GC marker remains')
            self.assertFalse(os.path.exists(marker), 'checklist marker remains')

    def test_13_rollback(self):
        # the data needs to be unique so that no other attachment link
        # the file so that the gc removes it
        unique_blob = os.urandom(16)
        with contextlib.closing(self.cr.savepoint()):
            a1 = self.env['ir.attachment'].create({'name': 'a1', 'raw': unique_blob})
            store_path = os.path.join(self.filestore, a1.store_fname)
            self.assertTrue(os.path.isfile(store_path), 'file exists')
            marker = os.path.join(self.filestore, 'checklist', a1.store_fname)
        os.utime(marker, (time.time() - 60,) * 2)
        with self.registry_test_mode(), self.registry.cursor() as cr:
            env = self.Attachment.env(cr=cr)
            self.Attachment.with_env(env)._gc_file_store_unsafe(grace_period=0)
            self.assertFalse(os.path.isfile(store_path), 'file removed')
            self.assertFalse(os.path.exists(store_path + GC_FILE_SUFFIX), 'GC payload remains')
            self.assertFalse(os.path.exists(marker + GC_FILE_SUFFIX), 'GC marker remains')
            self.assertFalse(os.path.exists(marker), 'checklist marker remains')

    def test_gc_shared_file(self):
        data = os.urandom(16)
        a = self.Attachment.create({'name': 'shared', 'raw': data})
        b = a.copy()
        fname = a.store_fname
        path = os.path.join(self.filestore, fname)
        marker = os.path.join(self.filestore, 'checklist', fname)
        mode = os.stat(path).st_mode
        a.unlink()
        os.utime(marker, (time.time() - 60,) * 2)
        with self.registry_test_mode(), self.registry.cursor() as cr:
            self.Attachment.with_env(self.Attachment.env(cr=cr))._gc_file_store_unsafe(grace_period=0)
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(os.stat(path).st_mode, mode)
        with open(path, 'rb') as f:
            self.assertEqual(f.read(), data)
        self.assertEqual(b.raw.content, data)

    def test_gc_retry(self):
        a = self.Attachment.create({'name': 'retry', 'raw': os.urandom(16)})
        fname = a.store_fname
        path = os.path.join(self.filestore, fname)
        marker = os.path.join(self.filestore, 'checklist', fname)
        a.unlink()
        os.utime(marker, (time.time() - 60,) * 2)
        unlink = os.unlink

        def fail_target(target, *args, **kwargs):
            if os.path.normcase(os.path.normpath(target)) == os.path.normcase(os.path.normpath(path + GC_FILE_SUFFIX)):
                raise OSError(errno.EIO, 'simulated deletion failure')
            return unlink(target, *args, **kwargs)

        with self.registry_test_mode(), self.registry.cursor() as cr:
            attachment = self.Attachment.with_env(self.Attachment.env(cr=cr))
            with mute_logger('odoo.addons.base.models.ir_attachment'):
                with patch('os.unlink', side_effect=fail_target):
                    attachment._gc_file_store_unsafe(grace_period=0)
            self.assertTrue(os.path.exists(path + GC_FILE_SUFFIX))
            self.assertTrue(os.path.exists(marker + GC_FILE_SUFFIX))
            attachment._gc_file_store_unsafe(grace_period=0)
            attachment._gc_file_store_unsafe(grace_period=0)
            self.assertFalse(os.path.exists(path))
            self.assertFalse(os.path.exists(path + GC_FILE_SUFFIX))
            self.assertFalse(os.path.exists(marker))
            self.assertFalse(os.path.exists(marker + GC_FILE_SUFFIX))

    @skipUnless(os.name == 'nt', 'Windows-specific filestore test')
    def test_gc_readonly_windows(self):
        a = self.Attachment.create({
            'name': 'readonly',
            'raw': os.urandom(16),
        })
        fname = a.store_fname
        path = os.path.join(self.filestore, fname)
        marker = os.path.join(self.filestore, 'checklist', fname)

        a.unlink()
        os.chmod(path, stat.S_IREAD)
        os.utime(marker, (time.time() - 60,) * 2)

        try:
            self.assertTrue(
                os.stat(path).st_file_attributes
                & stat.FILE_ATTRIBUTE_READONLY
            )
            with self.registry_test_mode(), self.registry.cursor() as cr:
                attachment = self.Attachment.with_env(
                    self.Attachment.env(cr=cr)
                )
                attachment._gc_file_store_unsafe(grace_period=0)

            self.assertFalse(os.path.exists(path))
            self.assertFalse(os.path.exists(path + GC_FILE_SUFFIX))
            self.assertFalse(os.path.exists(marker))
            self.assertFalse(os.path.exists(marker + GC_FILE_SUFFIX))
        finally:
            for candidate in (path, path + GC_FILE_SUFFIX):
                if os.path.exists(candidate):
                    os.chmod(candidate, stat.S_IWRITE)

    @skipUnless(os.name == 'nt', 'Windows-specific filestore test')
    def test_gc_readonly_retry_windows(self):
        a = self.Attachment.create({
            'name': 'readonly_retry',
            'raw': os.urandom(16),
        })
        fname = a.store_fname
        path = os.path.join(self.filestore, fname)
        marker = os.path.join(self.filestore, 'checklist', fname)
        gc_path = path + GC_FILE_SUFFIX

        a.unlink()
        os.chmod(path, stat.S_IREAD)
        os.utime(marker, (time.time() - 60,) * 2)

        unlink = os.unlink

        def fail_target(target, *args, **kwargs):
            if os.path.normcase(os.path.normpath(target)) == os.path.normcase(os.path.normpath(gc_path)):
                if os.stat(target).st_file_attributes & stat.FILE_ATTRIBUTE_READONLY:
                    raise PermissionError(errno.EACCES, 'readonly file')
                raise OSError(errno.EIO, 'simulated deletion failure')
            return unlink(target, *args, **kwargs)

        try:
            with self.registry_test_mode(), self.registry.cursor() as cr:
                attachment = self.Attachment.with_env(
                    self.Attachment.env(cr=cr)
                )

                with mute_logger('odoo.addons.base.models.ir_attachment'):
                    with patch('os.unlink', side_effect=fail_target):
                        attachment._gc_file_store_unsafe(grace_period=0)

                self.assertTrue(os.path.exists(gc_path))
                self.assertTrue(os.path.exists(marker + GC_FILE_SUFFIX))
                self.assertTrue(
                    os.stat(gc_path).st_file_attributes
                    & stat.FILE_ATTRIBUTE_READONLY
                )

                attachment._gc_file_store_unsafe(grace_period=0)
                attachment._gc_file_store_unsafe(grace_period=0)

                self.assertFalse(os.path.exists(path))
                self.assertFalse(os.path.exists(gc_path))
                self.assertFalse(os.path.exists(marker))
                self.assertFalse(os.path.exists(marker + GC_FILE_SUFFIX))
        finally:
            for candidate in (path, gc_path):
                if os.path.exists(candidate):
                    os.chmod(candidate, stat.S_IWRITE)

    @skipUnless(os.name == 'nt', 'Windows-specific filestore test')
    def test_gc_readonly_shared_windows(self):
        data = os.urandom(16)
        a = self.Attachment.create({
            'name': 'readonly_shared',
            'raw': data,
        })
        b = a.copy()
        fname = a.store_fname
        path = os.path.join(self.filestore, fname)
        marker = os.path.join(self.filestore, 'checklist', fname)

        os.chmod(path, stat.S_IREAD)

        try:
            a.unlink()
            os.utime(marker, (time.time() - 60,) * 2)

            with self.registry_test_mode(), self.registry.cursor() as cr:
                attachment = self.Attachment.with_env(
                    self.Attachment.env(cr=cr)
                )
                attachment._gc_file_store_unsafe(grace_period=0)

            self.assertTrue(os.path.isfile(path))
            self.assertTrue(
                os.stat(path).st_file_attributes
                & stat.FILE_ATTRIBUTE_READONLY
            )
            self.assertEqual(b.raw.content, data)

            with open(path, 'rb') as f:
                self.assertEqual(f.read(), data)
        finally:
            if os.path.exists(path):
                os.chmod(path, stat.S_IWRITE)

    def test_14_invalid_mimetype_with_correct_file_extension_no_post_processing(self):
        # test with fake svg with png mimetype
        unique_blob = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'
        a1 = self.Attachment.create({'name': 'a1', 'raw': unique_blob, 'mimetype': 'image/png'})
        self.assertEqual(a1.raw.content, unique_blob)
        self.assertEqual(a1.mimetype, 'image/png')

    def test_15_read_binary_is_lazy(self):
        self.env.invalidate_all()
        IrAttachment = self.registry['ir.attachment']
        main_partner = self.env.ref('base.main_partner')
        with patch.object(
            IrAttachment,
            '_file_read',
            side_effect=IrAttachment._file_read,
            autospec=True,
        ) as patch_file_read:
            self.env['res.partner'].search_read(
                [('id', 'in', main_partner.ids)], ['image_128'], load='web',
            )
            self.assertEqual(patch_file_read.call_count, 0)

    def test_16_upload_file(self):
        # Only try the attachment creation without the indexation
        with (
            patch(
                "odoo.addons.base.models.ir_attachment.IrAttachment._index",
                new=lambda *args, **kwargs: None,
            ),
            file_open('base/i18n/base.pot', 'rb') as f,
        ):
            # create the file
            a = self.env['ir.attachment']._upload_file(
                f,
                {'name': 'base.pot'},
            )
            self.assertTrue(a.raw.size, "No bytes written")
            # create the file again
            f.seek(0)
            a = self.env['ir.attachment']._upload_file(
                f,
                {'name': 'base.pot'},
            )
            self.assertTrue(a.raw.size, "No bytes written")

    def test_16_upload_stream_without_hardlink(self):
        """ A stream without a path is copied to the filestore when the file-system doesn't
        support hardlinks: the copy must have the content of the stream, not be empty. """
        data = b'\xff\xd8\xff' + b'a' * 4096
        with (
            patch(
                "odoo.addons.base.models.ir_attachment.IrAttachment._index",
                new=lambda *args, **kwargs: None,
            ),
            patch(
                "odoo.addons.base.models.ir_attachment.os.link",
                side_effect=OSError(errno.ENOTSUP, "no hardlinks"),
            ),
        ):
            attachment = self.env['ir.attachment']._upload_file(io.BytesIO(data), {'name': 'stream.bin'})
        self.assertEqual(attachment.raw.content, data)

    def test_16_create_unique_only_reuses_writable_attachments(self):
        """ create_unique() must not return an attachment the current user cannot write, as
        callers link new attachments to it (e.g. the resized variants of an uploaded image).
        """
        user_other = new_test_user(self.env, login='other_user', groups='base.group_user')
        vals = {'name': 'image.webp', 'raw': self.blob1_v, 'mimetype': 'image/webp'}
        # attachment of another user, not linked to any record (like an image variant)
        attachment_other = self.Attachment.with_user(user_other).create({**vals, 'public': True})

        Attachment = self.Attachment.with_user(self.user_demo)
        attachments = Attachment.create_unique([vals])
        self.assertNotIn(attachment_other, attachments)
        # a variant can be linked to the returned attachment, as the image field does
        Attachment.create({
            'name': 'image.jpg',
            'raw': self.blob2_v,
            'mimetype': 'image/jpeg',
            'res_model': 'ir.attachment',
            'res_id': attachments[0].id,
        })
        # the attachments of the current user are still reused
        self.assertEqual(Attachment.create_unique([vals]), attachments)

    def test_16_from_file_takes_little_memory(self):
        # The biggest file we reliably have is "i18n/base.pot" which is
        # only 1.3MiB. We use tracemalloc to make sure _upload_file uses
        # little memory when compared to create({'raw': file.read()}).

        def file_read():
            with file_open('base/i18n/base.pot', 'rb') as file:
                return self.env['ir.attachment'].create({
                    'name': 'base.pot',
                    'raw': file.read(),
                })

        def file_stream():
            with file_open('base/i18n/base.pot', 'rb') as f:
                return self.env['ir.attachment']._upload_file(
                    f,
                    {'name': 'base.pot'},
                )

        # Only try the attachment creation without the indexation
        with patch(
            "odoo.addons.base.models.ir_attachment.IrAttachment._index",
            new=lambda *args, **kwargs: None,
        ):
            # warmup outside of tracemalloc
            self.env['ir.attachment'].create({'name': 'empty', 'raw': b''})

            attach1, file_read_peak_memory_usage = measure_peak_memory(file_read)
            attach2, from_file_peak_memory_usage = measure_peak_memory(file_stream)

        base_pot = self.file_read('base/i18n/base.pot').content
        actual_size = os.stat(file_path('base/i18n/base.pot')).st_size
        self.assertTrue(attach1.file_size == attach2.file_size == actual_size,
                       (attach1.file_size, attach2.file_size, actual_size))
        self.assertEqual(attach1.checksum, attach2.checksum)
        self.assertTrue(attach1.raw.content == attach2.raw.content == base_pot)
        self.assertEqual(attach1.index_content, attach2.index_content)
        self.assertLess(from_file_peak_memory_usage, file_read_peak_memory_usage // 2,
            "_from_path(file.name) must be much more memory efficient than create({'raw': file.read()})")

    def test_17_text_file_index_memory_optimization(self):
        with file_open('base/i18n/base.pot', 'rb') as f:
            attach = self.env['ir.attachment']._upload_file(
                f,
                {'name': 'base.pot'},
            )
        self.assertTrue(attach.mimetype.startswith('text/'))

        def old_index(bin_data):
            words = re.findall(rb"[\x20-\x7E]{4,}", bin_data)
            return b"\n".join(words).decode("ascii")

        old_index_content, old_index_peak_memory_usage = measure_peak_memory(
            lambda: old_index(attach.raw)
        )
        new_index_content, new_index_peak_memory_usage = measure_peak_memory(
            lambda: attach._index(attach.raw, attach.mimetype, attach.checksum)
        )
        self.assertEqual(old_index_content, new_index_content)
        self.assertLess(new_index_peak_memory_usage, old_index_peak_memory_usage // 1.5,
            "new text index must be more memory efficient")


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestPermissions(TransactionCaseWithUserDemo):
    def setUp(self):
        super().setUp()
        # replace self.env(uid=1) with an actual user environment so rules apply
        self.env = self.env(user=self.user_demo)
        self.Attachments = self.env['ir.attachment']

        # create a record with an attachment and a rule allowing Read access
        # but preventing Create, Update, or Delete
        record = self.Attachments.create({'name': 'record1'})
        self.vals = {'name': 'attach', 'res_id': record.id, 'res_model': record._name}
        a = self.attachment = self.Attachments.create(self.vals)

        # prevent create, write and unlink accesses on record
        self.rule = self.env['ir.access'].sudo().create({
            'name': 'remove access to record %d' % record.id,
            'model_id': self.env['ir.model']._get_id(record._name),
            'operation': 'cud',
            'domain': "[('id', '!=', %s)]" % record.id,
        })
        self.env.flush_all()
        a.invalidate_recordset()

    def test_read_permission(self):
        """If the record can't be read, the attachment can't be read either
        If the attachment is public, the attachment can be read even if the record can't be read
        If the attachment has no res_model/res_id, it can be read by its author and admins only
        """
        # check that the information can be read out of the box
        self.attachment.raw
        # prevent read access on record
        self.rule.operation = 'crud'
        self.attachment.invalidate_recordset()
        with self.assertRaises(AccessError):
            self.attachment.raw

        # Make the attachment public
        self.attachment.sudo().public = True
        # Check the information can be read again
        self.attachment.raw
        # Remove the public access
        self.attachment.sudo().public = False
        # Check the record can no longer be accessed
        with self.assertRaises(AccessError):
            self.attachment.raw

        # Create an attachment as user without res_model/res_id
        attachment_user = self.Attachments.create({'name': 'foo'})
        # Check the user can access his own attachment
        attachment_user.raw
        # Create an attachment as superuser without res_model/res_id
        attachment_admin = self.Attachments.with_user(SUPERUSER_ID).create({'name': 'foo'})
        # Check the record cannot be accessed by a regular user
        with self.assertRaises(AccessError):
            attachment_admin.with_user(self.env.user).raw
        # Check the record can be accessed by an admin (other than superuser)
        admin_user = self.env.ref('base.user_admin')
        # Safety assert that base.user_admin is not the superuser, otherwise the test is useless
        self.assertNotEqual(SUPERUSER_ID, admin_user.id)
        attachment_admin.with_user(admin_user).raw

    def test_search_without_res_model(self):
        """A search without res_model returns the attachments the user may read,
        including the ones granted by an extra access rule."""
        Admin = self.Attachments.with_user(SUPERUSER_ID)
        own = self.Attachments.create({'name': 'search_own'})
        public = Admin.create({'name': 'search_public', 'public': True})
        Admin.create({'name': 'search_foreign'})
        token = Admin.create({'name': 'search_token', 'access_token': 'search-token'})
        linked = Admin.create({'name': 'search_linked', 'res_model': self.attachment._name, 'res_id': self.attachment.id})
        domain = [('name', '=like', 'search_%')]
        readable = (own + public + linked).sorted('id')

        self.assertEqual(self.Attachments.search(domain, order='id'), readable)
        self.assertEqual(self.Attachments.search_count(domain), 3)
        self.assertEqual(self.Attachments.search(domain, order='id', offset=1), readable[1:])
        self.assertEqual(self.Attachments.search(domain, order='id', limit=2), readable[:2])

        self.env['ir.access'].sudo().create({
            'name': 'read attachments with a token',
            'model_id': self.env['ir.model']._get_id('ir.attachment'),
            'group_id': self.env.ref('base.group_user').id,
            'operation': 'r',
            'domain': "[('access_token', '!=', False)]",
        })
        self.assertEqual(self.Attachments.search(domain, order='id'), (readable + token).sorted('id'))

    @mute_logger("odoo.addons.base.models.ir_access", "odoo.models")
    def test_field_read_permission(self):
        """If the record field can't be read,
        e.g. `groups="base.group_system"` on the field,
        the attachment can't be read either.
        """
        # check that the information can be read out of the box
        main_partner = self.env.ref('base.main_partner')
        self.assertTrue(main_partner.image_128)
        attachment = self.env['ir.attachment'].search([
            ('res_model', '=', 'res.partner'),
            ('res_id', '=', main_partner.id),
            ('res_field', '=', 'image_128')
        ])
        self.assertTrue(attachment.raw)
        with self.assertQueries([
            # security SQL contains public check or accessible field with
            # res_id IN accessible corecords for a given res_model
            """
            SELECT "ir_attachment"."id"
            FROM "ir_attachment"
            WHERE ("ir_attachment"."res_field" IN %s AND "ir_attachment"."res_id" IN %s AND "ir_attachment"."res_model" IN %s) AND (
                "ir_attachment"."public" IS TRUE
                OR (
                    ("ir_attachment"."res_field" IN %s OR "ir_attachment"."res_field" IS NULL)
                    AND "ir_attachment"."res_id" IN (
                        SELECT "res_partner"."id"
                        FROM "res_partner"
                        WHERE "res_partner"."id" IN %s AND (
                            ("res_partner"."company_id" IN %s OR "res_partner"."company_id" IS NULL)
                            OR "res_partner"."partner_share" IS NOT TRUE
                        )
                    )
                    AND "ir_attachment"."res_model" IN %s
                )
            )
            ORDER BY "ir_attachment"."id" DESC
            """
        ]):
            self.env['ir.attachment'].search([
                ('res_model', '=', 'res.partner'),
                ('res_id', '=', main_partner.id),
                ('res_field', '=', 'image_128')
            ])

        # Patch the field `res.partner.image_128` to make it unreadable by the demo user
        self.patch(self.env.registry['res.partner']._fields['image_128'], 'groups', 'base.group_system')
        self.env.transaction.clear()

        # Assert the field can't be read
        with self.assertRaises(AccessError):
            main_partner.image_128
        # Assert the attachment related to the field can't be read
        with self.assertRaises(AccessError):
            attachment.raw

    def test_search_res_access(self):
        self.rule.for_read = True
        self.attachment.invalidate_recordset()
        assert not self.attachment.has_access('read')

        # prevent search access on record
        assert self.attachment.sudo().name == 'attach'
        self.assertFalse(self.attachment.search([('name', '=', 'attach'), ('id', '>=', self.attachment.id)]))
        self.assertEqual(self.attachment.sudo().search([('name', '=', 'attach'), ('id', '>=', self.attachment.id)]), self.attachment)

        # need to patch it to inject a search_domain and avoid getting all records
        res_access_orig = self.registry['ir.attachment']._search_res_access

        def res_access_mock(model, *a):
            return res_access_orig(model.with_context(search_domain=Domain('id', '=', self.attachment.id)), *a)

        with patch.object(self.registry['ir.attachment'], '_search_res_access', res_access_mock):
            self.assertFalse(self.attachment.sudo().search([('name', '=', 'attach'), ('id', '>=', self.attachment.id), ('res_access_read', '=', True)]))

    def test_with_write_permissions(self):
        """With write permissions to the linked record, attachment can be
        created, updated, or deleted (or copied).
        """
        # enable write permission on linked record
        self.rule.operation = 'cd'
        attachment = self.Attachments.create(self.vals)
        attachment.copy()
        attachment.write({'raw': b'test'})
        attachment.unlink()

    def test_basic_modifications(self):
        """Lacking write access to the linked record means create, update, and
        delete on the attachment are forbidden
        """
        with self.assertRaises(AccessError):
            self.Attachments.create(self.vals)
        with self.assertRaises(AccessError):
            self.attachment.write({'raw': b'yay'})
        with self.assertRaises(AccessError):
            self.attachment.unlink()
        with self.assertRaises(AccessError):
            self.attachment.copy()

    def test_cross_record_copies(self):
        """Copying attachments between records (in the same model or not) adds
        wrinkles as the ACLs may diverge a lot more
        """
        # create an other unwritable record in a different model
        unwritable = self.env['res.users.apikeys.description'].create({'name': 'Unwritable'})
        with self.assertRaises(AccessError):
            unwritable.write({})  # checks unwritability
        # create a writable record in the same model
        writable = self.Attachments.create({'name': 'yes'})
        writable.name = 'canwrite'  # checks for writeability

        # can copy from a record with read permissions to one with write permissions
        copied = self.attachment.copy({'res_model': writable._name, 'res_id': writable.id})
        # can copy to self given write permission
        copied.copy()
        # can not copy back to record without write permission
        with self.assertRaises(AccessError):
            copied.copy({'res_id': self.vals['res_id']})

        # can not copy to a record without write permission
        with self.assertRaises(AccessError):
            self.attachment.copy({'res_model': unwritable._name, 'res_id': unwritable.id})
        # even from a record with write permissions
        with self.assertRaises(AccessError):
            copied.copy({'res_model': unwritable._name, 'res_id': unwritable.id})

    def test_write_error(self):
        # try to write a file in a place where we have no access
        # /proc is not writeable, check if we have an error raised
        with patch.object(IrAttachment, '_full_path', lambda self, path: '/proc/dummy_test'), self.assertRaises(OSError):
            self.env['ir.attachment']._file_write('test', io.BytesIO(b'test'))

    def test_write_chmod_permission_error(self):
        # On filesystems such as CIFS/SMB mounts, fchmod/chmod can raise PermissionError
        # (operation not permitted) when ownership is fixed at mount time.
        # Ensure _file_write gracefully continues without failing.
        with patch('os.fchmod', side_effect=PermissionError(1, 'Operation not permitted')), \
             patch('os.chmod', side_effect=PermissionError(1, 'Operation not permitted')):
            attachment = self.env['ir.attachment'].create({'name': 'cifs_test.txt', 'raw': b'test cifs content'})
            self.assertEqual(attachment.raw.content, b'test cifs content')

    def test_write_create_url_binary_attachment(self):
        with self.assertRaisesRegex(ValidationError, r"Sorry, you are not allowed to write on this document"):
            self.Attachments.create({'name': 'Py', 'url': '/blabla.js', 'raw': b'Something'})
        with self.assertRaisesRegex(ValidationError, r"Sorry, you are not allowed to write on this document"):
            self.Attachments.create({'name': 'Py', 'url': '/blabla.js', 'raw': b'Something'})
        with self.assertRaisesRegex(ValidationError, r"Sorry, you are not allowed to write on this document"):
            self.Attachments.with_context(default_url='/blabla.js').create({'name': 'Py', 'raw': b'Something'})

        existing_attachment = self.Attachments.create({'name': 'aaa'})
        with self.assertRaisesRegex(ValidationError, r"Sorry, you are not allowed to write on this document"):
            existing_attachment.url = '/blabla.js'
        existing_attachment.type = 'url'
        existing_attachment.url = '/blabla.js'

        with self.assertRaisesRegex(ValidationError, r"Sorry, you are not allowed to write on this document"):
            existing_attachment.type = 'binary'

    def test_circular_attachment(self):
        """An ir.attachment should not be attached to itself with
        its res_id. Upon write a UserError should be thrown.
        """

        Attachment = self.env['ir.attachment']
        document = Attachment.create({'name': 'document'})
        with self.assertRaises(ValidationError):
            document.write({
                'res_model': 'ir.attachment',
                'res_id': document.id
            })


class TestIrAttachmentForm(TransactionCase):

    def test_attachment_form_upload_raw(self):
        """Uploading a file into `raw` in `base.view_attachment_form` (which also
        updates `name`) must preserve the uploaded content on save and download.
        """
        content = b'hello attachment raw'
        with Form(self.env['ir.attachment'], view='base.view_attachment_form') as form:
            form.raw = base64.b64encode(content).decode()
            form.name = 'hello.txt'
        attachment = form.record

        self.assertEqual(attachment.file_size, len(content))
        self.assertEqual(attachment.raw.content, content)
        self.assertEqual(attachment.raw.filename, 'hello.txt')

        updated_content = b'updated attachment raw'
        with Form(attachment, view='base.view_attachment_form') as form:
            form.raw = base64.b64encode(updated_content).decode()
            form.name = 'updated.txt'

        self.assertEqual(attachment.file_size, len(updated_content))
        self.assertEqual(attachment.raw.content, updated_content)

        attachment.write({'name': 'renamed.txt'})
        self.assertEqual(attachment.raw.filename, 'renamed.txt')

        stream = self.env['ir.binary']._get_stream_from(
            attachment, 'raw', filename_field='name',
        )
        self.assertEqual(stream.size, len(updated_content))
        self.assertEqual(stream.download_name, 'renamed.txt')
        self.assertEqual(stream.read(), updated_content)
