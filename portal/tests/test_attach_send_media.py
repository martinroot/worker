import unittest

import attach_send


class AttachmentMediaTests(unittest.TestCase):
    def test_common_image_audio_and_video_types_use_native_media(self):
        self.assertEqual(attach_send.media_kind({'name':'shot.jpg'}),'photo')
        self.assertEqual(attach_send.media_kind({'name':'brief.mp3'}),'audio')
        self.assertEqual(attach_send.media_kind({'name':'clip.mp4'}),'video')
        self.assertEqual(attach_send.media_kind({'name':'anim.gif'}),'animation')
        self.assertEqual(attach_send.media_kind({'name':'archive.zip'}),'document')

    def test_photo_too_large_for_photo_route_falls_back_to_document(self):
        self.assertEqual(attach_send.media_kind({'name':'large.png','size':11*1024*1024}),'document')

    def test_multiple_photos_are_sent_with_photo_media_endpoint(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            paths=[]
            for name,data in [('one.jpg',b'one'),('two.png',b'two')]:
                path=Path(directory)/name;path.write_bytes(data);paths.append(str(path))
            captured=[]
            class Response:
                def __enter__(self): return self
                def __exit__(self,*args): return False
                def read(self): return b'{"ok":true,"result":{}}'
            def urlopen(request,timeout):
                captured.append(request);return Response()
            with patch('attach_send.urllib.request.urlopen',side_effect=urlopen):
                result=attach_send.послать_вложения('secret-token','-1001',[
                    {'name':'one.jpg','path':paths[0]},{'name':'two.png','path':paths[1]}])
        self.assertEqual(result,{'sent':2,'failed':0,'total':2})
        self.assertEqual([request.full_url.rsplit('/',1)[-1] for request in captured],['sendPhoto','sendPhoto'])
        self.assertNotIn('secret-token',captured[0].data.decode('utf-8',errors='replace'))

    def test_album_groups_separate_audio_and_documents(self):
        attachments=[
            {'name':'a.jpg','path':'a.jpg'}, {'name':'b.png','path':'b.png'},
            {'name':'music.mp3','path':'music.mp3'}, {'name':'source.docx','path':'source.docx'},
        ]
        groups=attach_send.group_attachments(attachments)
        self.assertEqual([(kind,len(items)) for kind,items in groups],[('photo',2),('audio',1),('document',1)])


if __name__=='__main__': unittest.main()
