"""rules_v2-zh.6 的最小测试：载体闸门、R3 ②/④、③ 归属、三类体裁裁决。

覆盖用户在 2026-11-28 / 2026-12-01 裁决里写死的条目：
1. 载体不核时 is_event 不被否决（只改 data_quality）；
2. R3 ②/④ 缺失时判不了，而不是判不是；
3. ③ 归属不在代码里，不影响 is_event；
4. 程序性公告判不是，已完成状态改变按实质判；
5. 拟议/方案类按 D1 延伸判是（future=true）；
6. 统计发布判不是，决定类不受影响。
"""

import copy
import datetime as dt
import importlib.util
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import timeline  # noqa: E402


def load_sample_validator():
    path = os.path.join(HERE, "..", "..", "tests", "check_ruleset_samples.py")
    spec = importlib.util.spec_from_file_location("check_ruleset_samples", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_item(title, url_kind="publisher"):
    return {
        "title": title,
        "link": "https://example.com/item",
        "url_kind": url_kind,
        "date": "2026-11-28T10:00:00Z",
        "excerpt": title,
        "source_name": "test",
        "fetched_at_utc": "2026-11-28T10:00:01Z",
    }


START = dt.date(2026, 11, 27)
END = dt.date(2026, 11, 28)


class CarrierGateTest(unittest.TestCase):
    def test_carrier_unverified_does_not_veto_is_event(self):
        """载体只写 data_quality；聚合跳转页仍应产出事件。"""
        ev, code = timeline.build_event(make_item("央行宣布降准降息", "aggregator"), START, END)
        self.assertIsNone(code, f"载体未核不应否决事件，实际 code={code}")
        self.assertIsNotNone(ev)
        self.assertEqual(ev["data_quality"], "unverified")

    def test_official_carrier_is_full(self):
        ev, code = timeline.build_event(make_item("央行宣布降准降息", "official"), START, END)
        self.assertIsNone(code)
        self.assertEqual(ev["data_quality"], "full")


class R3ExceptionTest(unittest.TestCase):
    def test_missing_time_or_unit_is_undecidable_not_reject(self):
        """①过、②缺 → 判不了（zh_aggregate_unverifiable），不是不是。"""
        _ev, code = timeline.build_event(make_item("光伏协会：签约光伏装机项目"), START, END)
        self.assertEqual(code, "zh_aggregate_unverifiable")

    def test_missing_scope_is_undecidable_not_reject(self):
        """①过、②过、④缺 → 判不了。"""
        _ev, code = timeline.build_event(
            make_item("多家企业协会：签约装机8000万千瓦（10月）"), START, END
        )
        self.assertEqual(code, "zh_aggregate_unverifiable")

    def test_no_publisher_is_not_event(self):
        """①不过 → 不算（zh_generalized_subject）。"""
        _ev, code = timeline.build_event(make_item("我国光伏装机签约8000万千瓦"), START, END)
        self.assertEqual(code, "zh_generalized_subject")

    def test_all_three_conditions_pass(self):
        """①②④齐备 → 例外成立，产出事件。"""
        ev, code = timeline.build_event(
            make_item("我国光伏协会：签约装机8000万千瓦（10月）"), START, END
        )
        self.assertIsNone(code, f"R3 例外应通过，实际 code={code}")
        self.assertIsNotNone(ev)


class AttributionTest(unittest.TestCase):
    def test_attribution_has_no_code_path_and_does_not_change_is_event(self):
        """③ 归属无分池可落：输出无 pool/attribution，且地区词不改变 is_event。"""
        ev1, code1 = timeline.build_event(
            make_item("云南能投签署合同收购光伏项目"), START, END
        )
        ev2, code2 = timeline.build_event(
            make_item("能投股份签署合同收购光伏项目"), START, END
        )
        self.assertIsNone(code1)
        self.assertIsNone(code2)
        self.assertIsNotNone(ev1)
        self.assertIsNotNone(ev2)
        for ev in (ev1, ev2):
            self.assertNotIn("pool", ev)
            self.assertNotIn("attribution", ev)


class FutureCommitmentTest(unittest.TestCase):
    """D1（用户裁决）：具名主体的未来承诺算事件，future=true；集体/调度类不算。"""

    def test_future_commitment_is_event(self):
        ev, code = timeline.build_event(
            make_item("中铝国际拟收购几内亚氧化铝项目"), START, END
        )
        self.assertIsNone(code, f"未来承诺应算事件，实际 code={code}")
        self.assertIsNotNone(ev)
        self.assertTrue(ev["future"])
        self.assertNotIn("tracking", ev)  # 追踪属应用层，不进判定输出

    def test_future_price_guidance_is_event(self):
        ev, code = timeline.build_event(make_item("苹果将涨价"), START, END)
        self.assertIsNone(code)
        self.assertTrue(ev["future"])

    def test_collective_future_is_not_event(self):
        ev, code = timeline.build_event(make_item("我国光伏将新增装机"), START, END)
        self.assertIsNone(ev)
        self.assertEqual(code, "zh_future_not_happened")

    def test_scheduled_meeting_is_not_commitment(self):
        ev, _code = timeline.build_event(
            make_item("中国石化将于11月28日召开股东大会"), START, END
        )
        self.assertIsNone(ev)


class TrackingStateTest(unittest.TestCase):
    """追踪是应用层状态：默认关、不写进规则集、不存在即关。"""

    def test_tracking_state_schema_and_default(self):
        path = os.path.join(HERE, "..", "..", "data", "tracking_state.json")
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
        self.assertEqual(state["version"], 1)
        self.assertEqual(state["layer"], "application")
        self.assertFalse(state["default_tracking"])
        self.assertEqual(state["items"], {})
        self.assertFalse(state["items"].get("not-exist", {}).get("tracking", False))


class GenreRulingTest(unittest.TestCase):
    """2026-12-01 三条体裁裁决：程序性 / 拟议方案 / 统计发布。"""

    def test_unknown_doc_form_falls_through(self):
        """开放集未命中：不进入程序性分支，继续后续判定。"""
        _ev, code = timeline.build_event(
            make_item("XX公司关于若干事项的说明"), START, END
        )
        self.assertNotEqual(code, "zh_procedural_disclosure")

    def test_procedural_notice_is_not_event(self):
        _ev, code = timeline.build_event(
            make_item("XX公司关于召开2026年第二次临时股东会的通知"), START, END
        )
        self.assertEqual(code, "zh_procedural_disclosure")

    def test_bare_resolution_is_not_event(self):
        _ev, code = timeline.build_event(
            make_item("XX公司第十届董事会第二十四次会议决议公告"), START, END
        )
        self.assertEqual(code, "zh_procedural_disclosure")

    def test_completed_state_change_is_judged_by_substance(self):
        """反例条款：披露已完成的状态改变，不因文种豁免。"""
        ev, code = timeline.build_event(
            make_item("XX公司关于控制权转让完成的公告"), START, END
        )
        self.assertIsNone(code, f"已完成状态改变应按实质判，实际 code={code}")
        self.assertIsNotNone(ev)

    def test_proposal_is_event_with_future_flag(self):
        ev, code = timeline.build_event(
            make_item("XX公司关于回购方案的公告"), START, END
        )
        self.assertIsNone(code, f"拟议/方案类应算事件，实际 code={code}")
        self.assertIsNotNone(ev)
        self.assertTrue(ev["future"])

    def test_statistical_release_is_not_event(self):
        _ev, code = timeline.build_event(
            make_item("国家统计局：10月CPI同比上涨2.1%"), START, END
        )
        self.assertEqual(code, "zh_statistical_release")

    def test_rate_decision_is_still_event(self):
        ev, code = timeline.build_event(make_item("央行决定降息"), START, END)
        self.assertIsNone(code, f"利率决议应仍算事件，实际 code={code}")
        self.assertIsNotNone(ev)

    def test_regulatory_new_rule_is_still_event(self):
        ev, code = timeline.build_event(make_item("交易所发布新规"), START, END)
        self.assertIsNone(code, f"监管新规发布应仍算事件，实际 code={code}")
        self.assertIsNotNone(ev)


class TitleSelfContainedTest(unittest.TestCase):
    """2026-12-02 §7.1.4：标题只有文种/进展/提示/情况/名单/摘要/收到文书 → 不是。"""

    def test_progress_only_disclosure_is_not_event(self):
        _ev, code = timeline.build_event(
            make_item("XX公司：关于回购公司股份进展的公告"), START, END
        )
        self.assertEqual(code, "zh_procedural_disclosure")

    def test_roster_disclosure_is_not_event(self):
        _ev, code = timeline.build_event(
            make_item("XX公司：关于回购股份事项前十名股东持股情况的公告"), START, END
        )
        self.assertEqual(code, "zh_procedural_disclosure")

    def test_receipt_without_outcome_is_not_event(self):
        _ev, code = timeline.build_event(
            make_item("XX公司：关于公司诉讼收到民事判决书的公告"), START, END
        )
        self.assertEqual(code, "zh_procedural_disclosure")

    def test_result_bearing_progress_is_not_procedural(self):
        """反例：进展标题里已含结果（完成注销），不按程序性判。"""
        _ev, code = timeline.build_event(
            make_item("XX公司：关于回购股份进展暨完成注销的公告"), START, END
        )
        self.assertNotEqual(code, "zh_procedural_disclosure")


class FilterWordFormTest(unittest.TestCase):
    """组 1（12 条）：补齐过滤器词形；未命中一律回退，不直接判不是。"""

    def test_meeting_is_activity(self):
        _ev, code = timeline.build_event(
            make_item("A党与B党举行领导人会谈，取得重大进展"), START, END
        )
        self.assertEqual(code, "zh_activity_no_allocation")

    def test_press_conference_is_activity(self):
        _ev, code = timeline.build_event(
            make_item("省委举行新闻发布会介绍和解读党代会精神"), START, END
        )
        self.assertEqual(code, "zh_activity_no_allocation")

    def test_carnival_launch_is_activity(self):
        _ev, code = timeline.build_event(
            make_item("CMG电影文化嘉年华·青岛专场启动"), START, END
        )
        self.assertEqual(code, "zh_activity_no_allocation")

    def test_juxi_is_unconfirmed_rumor(self):
        _ev, code = timeline.build_event(
            make_item("日本央行官员据悉认为12月加息的可能性很高"), START, END
        )
        self.assertEqual(code, "zh_unconfirmed_rumor")

    def test_message_person_is_unconfirmed_rumor(self):
        _ev, code = timeline.build_event(
            make_item("消息人士称SpaceX被踢出天基拦截器项目"), START, END
        )
        self.assertEqual(code, "zh_unconfirmed_rumor")

    def test_institute_head_is_research_opinion(self):
        _ev, code = timeline.build_event(
            make_item("华鑫证券研究所所长谭倩：稳市组合加码"), START, END
        )
        self.assertEqual(code, "zh_research_opinion")

    def test_southbound_net_buy_is_market_snapshot(self):
        _ev, code = timeline.build_event(
            make_item("南向资金净买逾13亿港元"), START, END
        )
        self.assertEqual(code, "zh_market_snapshot")

    def test_southbound_net_sell_is_market_snapshot(self):
        _ev, code = timeline.build_event(
            make_item("中芯国际遭南向资金净卖出9.40亿港元"), START, END
        )
        self.assertEqual(code, "zh_market_snapshot")

    def test_miit_statistics_is_statistical_release(self):
        _ev, code = timeline.build_event(
            make_item("工信部：前10个月集成电路设计收入同比增长22.4%"), START, END
        )
        self.assertEqual(code, "zh_statistical_release")

    def test_statement_is_not_event(self):
        _ev, code = timeline.build_event(
            make_item("特朗普称以色列完成组阁前不应打击伊朗"), START, END
        )
        self.assertEqual(code, "zh_statement_opinion")

    def test_tight_supply_is_trend(self):
        _ev, code = timeline.build_event(
            make_item("长飞光纤：光纤光缆供应偏紧，但未来需求存不确定性"), START, END
        )
        self.assertEqual(code, "zh_trend_or_evaluation")


class ActionSemanticsTest(unittest.TestCase):
    """组 3（4 条）：否定前置与语义过宽。"""

    def test_symbolic_rename_is_not_event(self):
        _ev, code = timeline.build_event(
            make_item("日本将展陈资料改为南京事件，外交部回应"), START, END
        )
        self.assertEqual(code, "zh_symbolic_rename")

    def test_court_arraignment_is_not_event(self):
        _ev, code = timeline.build_event(
            make_item("审判开庭，杜特尔特回答：我不认罪"), START, END
        )
        self.assertEqual(code, "zh_court_process")

    def test_negative_clarification_is_not_event(self):
        _ev, code = timeline.build_event(
            make_item("证通电子：未与华为就昇腾、欧拉业务领域开展合作"), START, END
        )
        self.assertEqual(code, "zh_negative_clarification")

    def test_thin_partnership_is_not_event(self):
        _ev, code = timeline.build_event(
            make_item("AI芯片公司Cerebras与英伟达合作加速智能体推理"), START, END
        )
        self.assertEqual(code, "zh_thin_partnership")

    def test_negated_action_does_not_hit_positive_word(self):
        rs = timeline.load_ruleset("zh")
        action, _anchor, _pos = timeline.detect_action("A公司未签署合同", rs)
        self.assertNotEqual(action, "deal")


class SevenRulings20261209Test(unittest.TestCase):
    """2026-12-09 F5–F11 七条歧义裁决（版本 `rules_v2-zh.8`）。"""

    def test_port_cumulative_visitors_is_not_event(self):
        """F5：口岸累计客流「突破 N 万人次」不算（§1.3 优先于 R3 例外）。"""
        _ev, code = timeline.build_event(
            make_item("今年以来厦门口岸出入境旅客量突破600万人次"), START, END
        )
        self.assertEqual(code, "zh_cumulative_statistic")

    def test_personal_self_reported_resignation_is_not_event(self):
        """F6：个人社交平台自述离职不算，等机构公告/任免记录。"""
        _ev, code = timeline.build_event(
            make_item("月之暗面开发者关系负责人自曝离职"), START, END
        )
        self.assertEqual(code, "zh_personal_self_report")

    def test_institutional_resignation_announcement_is_not_self_report(self):
        """F6 反例：机构公告的人事变动不被当作个人自述。"""
        _ev, code = timeline.build_event(make_item("XX公司董事长辞职公告"), START, END)
        self.assertNotEqual(code, "zh_personal_self_report")

    def test_engineering_milestone_is_not_event(self):
        """F8：贯通/封顶/架梁/试运行等在建中间节点不算。"""
        _ev, code = timeline.build_event(
            make_item("成渝铁路改造工程新金家岩隧道顺利贯通"), START, END
        )
        self.assertEqual(code, "zh_engineering_milestone")

    def test_project_commissioning_is_still_event(self):
        """F8 反例：贯通后已投产，按投产算事件。"""
        ev, code = timeline.build_event(
            make_item("成渝铁路改造工程新金家岩隧道贯通并投产"), START, END
        )
        self.assertIsNone(code, f"投产应算事件，实际 code={code}")
        self.assertIsNotNone(ev)

    def test_percapita_bonus_is_not_event(self):
        """F9：人均绩效奖金不算。"""
        _ev, code = timeline.build_event(
            make_item("SK海力士员工人均全年奖金或近400万元"), START, END
        )
        self.assertEqual(code, "zh_percapita_bonus")

    def test_bonus_announcement_with_total_and_resolution_is_still_event(self):
        """F9 反例：公司公告的「总额+决议」仍算。"""
        ev, code = timeline.build_event(
            make_item("XX公司公告：董事会审议通过员工奖金总额5亿元"), START, END
        )
        self.assertIsNone(code, f"总额+决议应算事件，实际 code={code}")
        self.assertIsNotNone(ev)

    def test_groundbreaking_with_total_investment_without_approval_is_not_event(self):
        """F10：开工 + 核准总投资不算；缺批复文号。"""
        _ev, code = timeline.build_event(
            make_item("赣江至赣南1000千伏交流输变电工程开工建设 总投资超72亿元"),
            START,
            END,
        )
        self.assertEqual(code, "zh_groundbreaking_no_approval")

    def test_groundbreaking_with_approval_doc_number_is_still_event(self):
        """F10 反例：带核准/批复文号的开工仍算。"""
        ev, code = timeline.build_event(
            make_item("国网江西电力输变电工程开工 总投资72亿元 获发改核准〔2026〕128号批复"),
            START,
            END,
        )
        self.assertIsNone(code, f"带批复文号应算事件，实际 code={code}")
        self.assertIsNotNone(ev)

    def test_progress_investment_is_not_event(self):
        """F11：进度型「已投放超1/3」不算。"""
        _ev, code = timeline.build_event(
            make_item("证券、基金公司积极运用互换便利工具 实际投放金额已超1/3"),
            START,
            END,
        )
        self.assertEqual(code, "zh_progress_aggregate")

    def test_first_or_single_investment_is_not_progress_aggregate(self):
        """F11 反例：首次/单笔/额度获批不由进度型过滤器拦截。"""
        _ev, code = timeline.build_event(
            make_item("中信证券首次投放100亿元互换便利资金"), START, END
        )
        self.assertNotEqual(code, "zh_progress_aggregate")

    def test_media_preview_is_not_event(self):
        """F7：媒体预告式「明日将发布」不算。"""
        _ev, code = timeline.build_event(
            make_item("腾讯明日将发布AI原生语音助手"), START, END
        )
        self.assertEqual(code, "zh_future_not_happened")

    def test_named_formal_future_commitment_is_still_event(self):
        """F7 护栏：具名主体的正式未来承诺仍算事件（future=true）。"""
        ev, code = timeline.build_event(
            make_item("中铝国际拟收购几内亚氧化铝项目"), START, END
        )
        self.assertIsNone(code, f"具名正式承诺应算事件，实际 code={code}")
        self.assertIsNotNone(ev)
        self.assertTrue(ev["future"])


class SamplesExecutableTest(unittest.TestCase):
    """samples 段必须真的能当断言跑：全过，且人为改坏一条即失败。"""

    def test_ruleset_samples_all_pass(self):
        validator = load_sample_validator()
        failures, checked = validator.validate_samples(timeline.load_ruleset("zh"))
        self.assertGreater(checked, 0)
        self.assertEqual(failures, [], "\n".join(failures))

    def test_corrupted_sample_expectation_fails(self):
        validator = load_sample_validator()
        rs = timeline.load_ruleset("zh")
        samples = copy.deepcopy(rs.samples)
        flipped = not samples["positive"][0]["expect"]["is_event"]
        samples["positive"][0]["expect"]["is_event"] = flipped
        failures, _checked = validator.validate_samples(rs, samples)
        self.assertTrue(failures, "改坏一条样本 expect 后校验必须失败")


class LangRenameDecouplingTest(unittest.TestCase):
    """引擎不依赖 zh 字面量：只改 lang 的等价规则集必须产出逐条相同的判定。"""

    def test_renamed_lang_ruleset_gives_identical_verdicts(self):
        zh_path = os.path.join(HERE, "rulesets", "zh.json")
        with open(zh_path, encoding="utf-8") as fh:
            zh_data = json.load(fh)
        xx_data = copy.deepcopy(zh_data)
        xx_data["lang"] = "xx"
        rs_zh = timeline.Ruleset(zh_data)
        rs_xx = timeline.Ruleset(xx_data)
        self.assertEqual(rs_xx.lang, "xx")

        items_path = os.path.join(HERE, "zh_fresh_20261129", "items.json")
        with open(items_path, encoding="utf-8") as fh:
            items = json.load(fh)["items"]
        from eval_external_sample import to_raw  # noqa: E402

        start, end = dt.date(2020, 1, 1), dt.date(2026, 12, 31)
        for item in items:
            raw = to_raw(item)
            got_zh = timeline.build_event(raw, start, end, ruleset=rs_zh)
            got_xx = timeline.build_event(raw, start, end, ruleset=rs_xx)
            self.assertEqual(
                got_xx,
                got_zh,
                f"{item.get('id')} 在派生规则集下判定不同",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
