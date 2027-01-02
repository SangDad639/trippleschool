"""Shopee status on account cards, saved products and scheduled searches. Local simulated state only."""
import unittest

from test_ui_products import PageCase


class ShopeePauseTests(PageCase):
    def setUp(self):
        super().setUp()
        self.open("input")
        self.page.evaluate("""() => {
          clearInterval(poll);
          const a=state.accounts.find(a=>a.service==='sp');
          a.fresh=true;
          a.checks={signedIn:{ok:true},links:{ok:false,reason:'obsolete'}};
          a.spStatus={remaining:3661,until:'2030-04-02T00:30:00+07:00',reason:'wait <test>',hold:'',shared:true,
                      search:{state:'wait',text:'พักค้นหา'},link:{state:'unknown',text:'ยังไม่ได้ตรวจลิงก์'}};
          state.accounts.push({...a,id:'second',name:'อีกเครื่อง',spStatus:{...a.spStatus}});
          draw();
        }""")

    def test_dashboard_distinguishes_waiting_for_chrome_from_timed_limit(self):
        self.page.evaluate("""() => {
          const a=acct('second');
          state.holds[a.id]='captcha';
          a.spStatus.hold='captcha';
          tab='dashboard';
          draw();
        }""")
        self.assertIn("พักค้นหา 2 จาก 2 รายการ", self.page.locator("main").inner_text())
        self.assertNotIn("CAPTCHA", self.page.locator("main").inner_text())
        self.assertFalse(self.page.locator('main [data-action="connect:second"]').count())
        self.page.evaluate("""() => {
          const a=acct('second');
          a.spStatus.remaining=0;
          a.progress='verification';
          draw();
        }""")
        self.assertNotIn("CAPTCHA", self.page.locator("main").inner_text())
        self.page.evaluate("() => { acct('second').progress='loginRequired';draw(); }")
        self.text("รอคุณเข้าสู่ระบบ Shopee ใน Chrome")
        self.page.evaluate("() => { acct('second').progress='challenge';draw(); }")
        self.text("รอคุณแก้ CAPTCHA ใน Chrome")
        self.assertFalse(self.page.locator('main [data-action="connect:second"]').count())
        self.page.evaluate("() => { acct('second').progress='';draw(); }")
        self.assertTrue(self.page.locator('main [data-action="connect:second"]').is_enabled())

    def test_hold_and_timer_only_pause_replenishment_not_the_flow(self):
        messages = self.page.evaluate("""() => {
          const a=acct('second');
          state.holds[a.id]='captcha';
          a.spStatus.hold='captcha';
          const r={id:'held',name:'คลัง',active:false,primeReserve:true,sp:a.id,hold:'captcha',
            reserveTarget:4,reserveStatus:{ready:3},events:[],schedule:{}};
          const paused=[status(r),activityContent(r),stockBlocked(r),attention().length];
          r.active=true;
          const active=status(r);
          r.reserveStatus.ready=0;
          const empty=status(r);
          a.spStatus.remaining=0;
          a.progress='challenge';
          const actual=status(r);
          return {paused,active,empty,actual};
        }""")
        status, panel, disabled, count = messages["paused"]
        self.assertIn("พักโพสต์", status[0])
        self.assertIn("3 / 4", status[0])
        self.assertIn("พักค้นหาและเติมคลังถึง", panel)
        self.assertNotIn("ยืนยันตัวตน", panel)
        self.assertNotIn("CAPTCHA", panel)
        self.assertFalse(disabled)
        self.assertEqual(count, 0)
        self.assertEqual(messages["active"][1], "green")
        self.assertIn("พักค้นหา", messages["empty"][0])
        self.assertIn("CAPTCHA", messages["actual"][0])

    def test_list_denied_keeps_verified_inventory_visible_without_claiming_login(self):
        state = self.page.evaluate("""() => {
          const a=acct('second');
          state.holds[a.id]='login';
          a.connected=false;
          Object.assign(a.spStatus,{listDenied:true,remaining:0,hold:'login'});
          const r={id:'held',name:'คลัง',active:false,primeReserve:true,sp:a.id,hold:'login',
            reserveTarget:4,reserveStatus:{ready:3},events:[],schedule:{}};
          return [status(r)[0],activityContent(r),stockBlocked(r),spBlocked(a)];
        }""")
        self.assertIn('3 / 4', state[0])
        self.assertIn('อ่านรายการสินค้าใหม่ไม่ได้', state[1])
        self.assertNotIn('CAPTCHA', state[1])
        self.assertEqual(state[2:], [False, True])

    def test_account_timer_does_not_replace_the_card_and_unlocks_at_expiry(self):
        card = self.page.get_by_role("region", name="บัญชี Shopee Affiliate", exact=True)
        connect = card.locator('[data-action^="connect:"]')
        recheck = card.locator('[data-action^="accountRecheck:"]')
        self.assertTrue(connect.is_disabled() and recheck.is_disabled())
        self.assertNotIn("obsolete", card.inner_text())
        for expected in ("ค้นหาสินค้า", "สร้างลิงก์ Affiliate", "ยังไม่ได้ตรวจลิงก์", "wait <test>",
                         "ใช้เวลาพักร่วม", "00:30", "01:01:01"):
            self.assertIn(expected, card.inner_text())
        self.page.evaluate("""() => {
          document.querySelector('[data-sp-wait]').dataset.kept='yes';
          for(const a of state.accounts)if(a.spStatus)a.spStatus.remaining=3600;
          draw(true);
        }""")
        self.assertIn("01:00:00", card.locator('[data-kept="yes"]').inner_text())
        self.page.select_option('#input-sp', 'second')
        self.assertTrue(connect.is_disabled() and recheck.is_disabled())
        self.page.evaluate("""() => {
          const s=acct('second').spStatus;
          Object.assign(s,{remaining:0,until:'',hold:'captcha',reason:'กรุณายืนยันตัวตน'});
          draw(true);
        }""")
        self.assertTrue(connect.is_enabled() and recheck.is_disabled())
        self.assertEqual(card.locator('[role="timer"]').count(), 0)
        self.page.evaluate("() => {acct('second').spStatus.hold='';draw(true)}")
        self.assertTrue(connect.is_enabled() and recheck.is_enabled())
        self.assertEqual(connect.inner_text().strip(), "เปิด Shopee เพื่อตรวจบัญชี")

    def test_verified_links_remain_usable_and_fresh_requests_are_disabled(self):
        self.page.evaluate("""() => {
          tab='products';
          ppPickAccount();
          pp.preview={rules:{},removed:[],updatedAt:new Date().toISOString(),simulated:true,items:[
             {id:'new',name:'ใหม่'},{id:'known',name:'เดิม',link:{link:'https://s.shopee.co.th/test',checked:'same'}}]};
          pp.sig=[pp.account,undefined,undefined,undefined,undefined,ppListsStamp()].join('|');
          draw();
        }""")
        def by_action(action):
            return self.page.locator(f'[data-action="{action}"]')

        self.assertTrue(by_action('ppSearch').is_disabled())
        self.assertTrue(by_action('ppLink:new').is_disabled())
        self.assertTrue(by_action('ppCopy:known').is_enabled())
        self.assertTrue(by_action('ppSelect:known').is_enabled())
        self.click('ppSection:links')
        self.assertTrue(by_action('ptCheckLinks').is_disabled())

    def test_dashboard_does_not_count_paused_cards_as_ready(self):
        shown = self.page.evaluate("() => healthList()")
        self.assertIn("พักค้นหา 2 จาก 2 รายการ", shown)
        self.assertIn("00:30", shown)

    def test_deadlines_check_every_search_including_future_slots(self):
        self.assertTrue(self.page.evaluate("""() => {
          const a=state.accounts.find(a=>a.service==='sp');
          const end=Date.parse(a.spStatus.until)/1000, row={sp:a.id};
          const t={stage:'search',retryAt:end-1};
          return nextCheck(t,row)===end && nextCheck({...t,stage:'render'},row)===end-1;
        }"""))
        warning = self.page.evaluate("""() => {
          const a=state.accounts.find(a=>a.service==='sp'), row={active:true,id:'flow',sp:a.id};
          const at=hour=>'2030-04-01T'+hour+':00:00+07:00';
          const until=Date.parse(a.spStatus.until)/1000;
          const slot=(hour,offset)=>({row:row.id,stage:'search',at:at(hour),intent:'publish',
                      legs:{ph:{deadline:until+offset}}});
          state.tasks=[slot(21,-5400),slot(22,-1800),slot(23,1800),{...slot(20,-9000),stage:'cancelled'}];
          return searchDeadlineWarning(row);
        }""")
        self.assertIn('21:00', warning)
        self.assertIn('22:00', warning)
        self.assertIn('00:30', warning)
        self.assertNotIn('20:00', warning)
        self.assertEqual(warning.count('หมดเวลา'), 2)
        warning = self.page.evaluate("""() => {
          const a=state.accounts.find(a=>a.service==='sp');
          const row={active:true,id:'flow',sp:a.id,reserveStatus:{ready:0,fallback:1}};
          for(const t of state.tasks)t.slot=t.at;
          return searchDeadlineWarning(row);
        }""")
        self.assertNotIn('21:00', warning)
        self.assertIn('22:00', warning)


if __name__ == "__main__":
    unittest.main()
