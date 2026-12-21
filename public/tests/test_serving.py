import unittest
from nutri_serving import scanner_nutrition, serving_measure
import basket_scoring as bs

class ServingTests(unittest.TestCase):
    def scan(self,rows,size='',text=''):
        return scanner_nutrition({'rows':[{'label':k,'value':v} for k,v in rows],'serving_size':size,'text':text,'ai_used':True})
    def test_30g(self):
        r=self.scan([('Energy','500 kcal per 100 g'),('Sugar','20 g per 100 g'),('Protein','10 g per 100 g'),('Fat','25 g per 100 g'),('Sodium','400 mg per 100 g')],'1 biscuit (30g)')
        self.assertEqual({x['key']:x['per_serving'] for x in r['items']},{'energy':150,'fat':7.5,'protein':3,'sugar':6,'sodium':120})
    def test_serving_only(self):
        r=self.scan([('Energy','150 kcal per serving')],'30g'); self.assertEqual(r['items'][0]['per100'],500); self.assertEqual(r['items'][0]['per_serving'],150)
    def test_two_columns(self):
        r=self.scan([('Energy','per 100 g: 500 kcal; per serving: 150 kcal')],'30g'); self.assertEqual(r['items'][0]['per_serving'],150)
    def test_unknown_portion(self):
        r=self.scan([('Energy','150 kcal per serving')]); self.assertIsNone(r['items'][0]['per100']); self.assertEqual(r['items'][0]['per_serving'],150)
    def test_mass_volume_mismatch(self):
        r=self.scan([('Energy','50 kcal per 100 ml')],'30g'); self.assertTrue(r['unit_mismatch']); self.assertEqual(r['items'],[])
    def test_liquid(self):
        r=self.scan([('Energy','50 kcal per 100 ml')],'1 cup (240ml)'); self.assertEqual(r['unit'],'ml'); self.assertEqual(r['items'][0]['per_serving'],120)
    def test_unknown_basis(self):
        r=self.scan([('Energy','150 kcal')],'100g','Serving size: 100g'); self.assertFalse(r['basis_confirmed'])
    def test_serving_formats(self):
        for text,val,u in [('Serving size: 30g',30,'g'),('Per serving: 25g',25,'g'),('1 serving = 40g',40,'g'),('1 scoop (35g)',35,'g'),('1 cup (240ml)',240,'ml'),('1 packet (60g)',60,'g')]:
            self.assertEqual(serving_measure('',text),(val,u)) if text.startswith(('Serving','Per','1 serving')) else self.assertEqual(serving_measure(text,''),(val,u))
    def test_energy_units(self):
        r=self.scan([('Energy','418.4 kJ per 100 g')],'25g'); self.assertAlmostEqual(r['items'][0]['per_serving'],25)
    def test_existing_basket_score(self):
        vals={'energy':400,'sugar':10,'satfat':3,'sodium':300,'fibre':4,'protein':10}
        self.assertTrue(bs.score_values(vals)['available'])

if __name__=='__main__': unittest.main()
