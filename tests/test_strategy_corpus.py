import json
import unittest
from pathlib import Path
from server import classify, STRATEGIES, extract_note_source

ROOT=Path(__file__).resolve().parent

class StrategyCorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus=json.loads((ROOT/'strategy_corpus.json').read_text(encoding='utf-8'))

    def test_four_field_corpus_and_all_nine_intents(self):
        self.assertTrue(all(set(row)=={'user_input','avoid_reply','target_style','background_execution'} for row in self.corpus))
        expected={
            0:'随口感慨',1:'分享感受',2:'观点讨论',3:'自由倾诉',4:'辅助表达',5:'内容提问',
            6:'社区探索',7:'记录需求',8:'结束交流'
        }
        for i,intent in expected.items():
            with self.subTest(i=i): self.assertIn(intent,classify(self.corpus[i]['user_input']))
        self.assertEqual(classify(self.corpus[10]['user_input']),['随口感慨'])
        self.assertEqual(set(STRATEGIES),set(expected.values())|{'随口感慨'})

    def test_multiple_intents_can_coexist(self):
        self.assertEqual(set(classify(self.corpus[9]['user_input'])),{'自由倾诉','分享感受'})

    def test_note_extraction_preserves_original_and_source(self):
        text,source=extract_note_source('帮我记一下：我喜欢他愿意为自己做决定。')
        self.assertEqual(text,'我喜欢他愿意为自己做决定。')
        self.assertIsNone(source)
        previous=[{'id':'msg-previous','role':'user','content':'我羡慕他愿意为自己做决定。'}]
        text,source=extract_note_source('对对，帮我记一下吧。',previous)
        self.assertEqual(text,previous[0]['content'])
        self.assertEqual(source,'msg-previous')

if __name__=='__main__': unittest.main()
