import unittest
from wiki import Publication, WikiError, revision, resolve
TARGET='20-Projetos/Projeto - Exemplo.md'
BASE='# Exemplo\nEstado inicial.\n'
EVIDENCE=('40-Agentes/Agente/Checkpoint exemplo.md',)
def pub(parent=None,body='# Exemplo\nEstado confirmado.\n',when='2026-12-25'):
    return Publication(TARGET,parent or revision(BASE),EVIDENCE,when,body)

class WikiTests(unittest.TestCase):
    def test_format_roundtrip_unicode(self):
        p=pub();self.assertEqual(Publication.parse(p.encode()),p)
        self.assertEqual(len(p.digest),64)
    def test_chain_preserves_original(self):
        p=pub();q=pub(p.digest,'# Exemplo\nNovo estado.\n','2026-12-26')
        self.assertEqual(resolve(TARGET,BASE,[q,p])['body'],q.body)
        self.assertEqual(resolve(TARGET,BASE,[])['body'],BASE)
    def test_conflict_and_changed_base(self):
        p=pub();q=pub(body='Outro estado')
        self.assertEqual(resolve(TARGET,BASE,[p,q])['status'],'conflict')
        self.assertEqual(resolve(TARGET,'Mudança do proprietário',[p])['status'],'stale_or_unlinked')
    def test_unlinked_and_older_date(self):
        p=pub();q=pub('0'*64,'Não ligado')
        self.assertEqual(resolve(TARGET,BASE,[p,q])['status'],'stale_or_unlinked')
        q=pub(p.digest,'Anterior','2026-12-24')
        self.assertEqual(resolve(TARGET,BASE,[p,q])['status'],'conflict')
    def test_duplicate_and_untrusted_fields(self):
        p=pub()
        with self.assertRaises(WikiError):resolve(TARGET,BASE,[p,p])
        for raw in (p.encode().replace('"as_of":','"other":'),p.encode().replace('"parent":','"parent":"x","parent":')):
            with self.assertRaises(WikiError):Publication.parse(raw)
    def test_escape_and_protected_target(self):
        for target in ('40-Agentes/Agente/AGENTS.md','20-Projetos/../foo.md','10-Decisões/Status.md'):
            with self.assertRaises(WikiError):Publication(target,revision(BASE),EVIDENCE,'2026-12-25','body')
        with self.assertRaises(WikiError):Publication(TARGET,revision(BASE),('40-Agentes/../foo.md',),'2026-12-25','body')
    def test_metadata_cannot_close_comment(self):
        p=Publication(TARGET,revision(BASE),('40-Agentes/Agente/x-->y.md',),'2026-12-25','body')
        self.assertEqual(p.encode().count('-->'),1)
        self.assertEqual(Publication.parse(p.encode()),p)
