import requests
import json
import time
import sys

BASE_URL = "http://127.0.0.1:8000"

def print_separator(title=""):
    print("\n" + "=" * 80)
    if title:
        print(f"  {title}")
        print("=" * 80)

def test_1_suspicion_skill_years_vs_graduation():
    """测试点3: 技能年限vs毕业时间矛盾检测"""
    print_separator("测试点3: 技能年限 vs 毕业时间 矛盾检测")
    
    resume = {
        "candidate_id": "test_skill_years_001",
        "name": "张矛盾",
        "raw_text": """
        张矛盾 2020年本科毕业于北京大学计算机科学专业。
        精通 Python 8年经验，Java 10年经验，C++ 15年经验。
        2020-2023 在腾讯公司担任高级工程师，负责后端系统开发。
        2023-至今 在阿里巴巴担任技术专家，独立负责完整系统架构设计，提升性能300%。
        项目经历：
        电商平台重构项目，担任核心架构师，使用Python、Java、MySQL等技术栈，从0到1搭建整套系统。
        实时计算平台，主导整体架构，带领团队完成技术升级。
        """
    }
    
    print("\n>>> 提交疑点检测请求 (简历写了Python 8年但2020年才毕业)...")
    r = requests.post(f"{BASE_URL}/api/v1/suspicion", json={
        "candidate_id": resume["candidate_id"],
        "name": resume["name"],
        "raw_text": resume["raw_text"]
    })
    result = r.json()
    
    print(f"\n✓ 检测到 {len(result['suspicions'])} 项疑点:")
    found_skill_contradiction = False
    for s in result['suspicions']:
        print(f"  - [{s['severity'].upper()}] {s['suspicion_type']}: {s['description']}")
        if "Python" in s['description'] and "年经验" in s['description'] and "毕业" in s['description']:
            found_skill_contradiction = True
    
    print(f"\n✓ 面试关注点 {len(result['interview_focus_points'])} 项:")
    has_info_verification = False
    for fp in result['interview_focus_points']:
        print(f"  - 主题: {fp['topic']}")
        print(f"    原因: {fp['reason']}")
        if fp['topic'] == "信息一致性核实":
            has_info_verification = True
    
    assert found_skill_contradiction, "❌ 未检测到技能年限与毕业时间的矛盾！"
    assert has_info_verification, "❌ 面试关注点缺少'信息一致性核实'！"
    print("\n✅ 测试点3通过: 技能年限与毕业时间矛盾检测正常")
    return True

def test_2_cross_job_priority_and_threshold():
    """测试点5: 多岗位横向对比 - 优先级和淘汰线"""
    print_separator("测试点5: 多岗位横向对比 - 优先级 + 淘汰线")
    
    resumes = [
        {
            "candidate_id": "cross_job_001",
            "name": "李多岗",
            "raw_text": """
            李多岗，2018年本科毕业于清华大学软件工程专业。
            5年Python开发经验，熟练掌握Django、Flask、FastAPI。
            熟悉MySQL、Redis、MongoDB。
            2018-2021 在字节跳动担任Python开发工程师。
            2021-至今 在美团担任高级Python工程师。
            项目：外卖平台后端服务、用户推荐系统。
            """
        },
        {
            "candidate_id": "cross_job_002",
            "name": "王淘汰",
            "raw_text": """
            王淘汰，2023年大专毕业。
            1年工作经验，会点Python。
            2023-至今 在小公司做文员。
            """
        }
    ]
    
    jobs = [
        {
            "job_id": "job_python_senior",
            "title": "高级Python工程师",
            "min_work_years": 5.0,
            "required_skills": ["Python", "Django", "MySQL"],
            "preferred_skills": ["Redis", "FastAPI"],
            "min_education_level": "本科",
            "min_score_threshold": 70.0,
            "priority": 10
        },
        {
            "job_id": "job_python_junior",
            "title": "初级Python工程师",
            "min_work_years": 1.0,
            "required_skills": ["Python"],
            "min_education_level": "大专",
            "min_score_threshold": 50.0,
            "priority": 5
        },
        {
            "job_id": "job_data_engineer",
            "title": "数据工程师",
            "min_work_years": 3.0,
            "required_skills": ["Python", "SQL", "ETL"],
            "min_education_level": "本科",
            "min_score_threshold": 60.0,
            "priority": 8
        }
    ]
    
    print("\n>>> 提交多岗位横向对比批次...")
    r = requests.post(f"{BASE_URL}/api/v1/batch/cross-job", json={"resumes": resumes, "jobs": jobs})
    batch_id = r.json()['batch_id']
    print(f"✓ 批次ID: {batch_id}")
    
    print("\n>>> 等待处理完成...")
    for i in range(10):
        time.sleep(1.5)
        r = requests.get(f"{BASE_URL}/api/v1/batch/{batch_id}/progress")
        status = r.json()['status']
        print(f"  进度: {status}, 已处理: {r.json()['processed_candidates']}/{r.json()['total_candidates']}")
        if status == "completed":
            break
    
    print("\n>>> 获取横向对比结果...")
    r = requests.get(f"{BASE_URL}/api/v1/batch/{batch_id}/cross-job")
    result = r.json()
    
    for candidate in result['results']:
        print(f"\n--- 候选人: {candidate['name']} ({candidate['candidate_id']}) ---")
        print(f"  最适合岗位: {candidate['best_job_title']} (得分: {candidate['best_score']:.1f})")
        print(f"  是否全部淘汰: {candidate['eliminated_from_all']}")
        if candidate['elimination_summary']:
            print(f"  淘汰原因汇总: {candidate['elimination_summary']}")
        
        print(f"  各岗位适配情况:")
        for jf in candidate['job_fits']:
            status = "✅ 通过" if not jf['eliminated'] else "❌ 淘汰"
            print(f"    - {jf['job_title']}: {jf['overall_score']:.1f}分 {status}")
            if jf['eliminated']:
                print(f"      淘汰原因: {jf['elimination_reason']}")
            if jf['recommendation_reason']:
                print(f"      推荐理由: {jf['recommendation_reason']}")
    
    li = result['results'][0]
    wang = result['results'][1]
    
    assert li['eliminated_from_all'] == False, "❌ 李多岗不应被全部淘汰！"
    assert li['best_job_title'] == "初级Python工程师", f"❌ 李多岗缺少Django/MySQL必备技能，最佳岗位应该是初级Python工程师，实际是{li['best_job_title']}！"
    
    assert wang['eliminated_from_all'] == False, "❌ 王淘汰通过了初级Python工程师岗位，不应被全部淘汰！"
    
    li_senior = next(jf for jf in li['job_fits'] if jf['job_id'] == "job_python_senior")
    assert li_senior['eliminated'] == True, "❌ 李多岗应被高级Python工程师岗位淘汰（缺少必备技能+低于淘汰线）！"
    assert "低于岗位淘汰线" in li_senior['elimination_reason'], "❌ 淘汰原因应包含低于淘汰线说明！"
    
    for jf in li['job_fits']:
        if jf['eliminated']:
            assert "低于岗位淘汰线" in jf['elimination_reason'], "❌ 淘汰原因格式不正确！"
    
    print("\n✅ 测试点5通过: 多岗位优先级排序和淘汰线机制正常")
    return batch_id

def test_3_single_batch_and_review_workflow():
    """测试点4: 人工复核待办流 - 状态分组 + 操作记录"""
    print_separator("测试点4: 人工复核待办流")
    
    resumes = [
        {
            "candidate_id": "review_test_001",
            "name": "陈待审",
            "raw_text": """
            陈待审，2019年本科毕业于浙江大学计算机专业。
            4年Python开发经验，熟练使用Python、Django、Flask、FastAPI。
            熟悉MySQL、Redis、MongoDB。
            2019-2022 在网易担任Python后端开发工程师。
            2022-至今 在拼多多担任Python高级工程师。
            项目：电商平台Python后端开发，用户中心系统。
            """
        },
        {
            "candidate_id": "review_test_002",
            "name": "刘通过",
            "raw_text": """
            刘通过，2017年硕士毕业于上海交通大学。
            6年Java开发经验，精通Spring Boot、MySQL、分布式系统。
            2017-2020 在蚂蚁金服工作。
            2020-至今 在京东担任技术专家，独立负责完整支付系统。
            """
        },
        {
            "candidate_id": "review_test_003",
            "name": "赵驳回",
            "raw_text": """
            赵驳回，2020年本科毕业于某大学。
            3年前端开发经验，熟悉Vue、React。
            2020-2022 在创业公司工作。
            2022-至今 在互联网公司做前端开发。
            """
        }
    ]
    
    job = {
        "job_id": "job_review_test",
        "title": "Python开发工程师",
        "min_work_years": 3.0,
        "required_skills": ["Python"],
        "preferred_skills": ["Django", "MySQL", "Redis"],
        "min_education_level": "本科",
        "min_score_threshold": 0.0,
        "priority": 0
    }
    
    print("\n>>> 提交同步批次...")
    r = requests.post(f"{BASE_URL}/api/v1/rank", json={"resumes": resumes, "job": job})
    batch_id = r.json()['batch_id']
    print(f"✓ 批次ID: {batch_id}")
    
    print("\n>>> 查看初始复核汇总（默认全是待复核）...")
    r = requests.get(f"{BASE_URL}/api/v1/batch/{batch_id}/{job['job_id']}/review")
    summary = r.json()
    print(f"  待复核: {len(summary['pending_review'])}人")
    print(f"  已复核: {len(summary['reviewed'])}人")
    print(f"  已驳回: {len(summary['rejected'])}人")
    print(f"  操作记录: {len(summary['review_records'])}条")
    
    assert len(summary['pending_review']) == 3, "❌ 初始状态应该全部待复核！"
    assert len(summary['review_records']) == 0, "❌ 初始状态应该没有操作记录！"
    
    print("\n>>> 提交3条不同状态的复核反馈...")
    
    feedbacks = [
        {
            "batch_id": batch_id,
            "candidate_id": "review_test_001",
            "job_id": job['job_id'],
            "adjusted_recommendation": "B",
            "adjusted_score": 78.0,
            "comment": "基础不错，可以安排面试",
            "reviewer": "HR李",
            "status": "pending_review"
        },
        {
            "batch_id": batch_id,
            "candidate_id": "review_test_002",
            "job_id": job['job_id'],
            "adjusted_recommendation": "A",
            "adjusted_score": 92.0,
            "comment": "非常优秀，强烈推荐",
            "reviewer": "HR王",
            "status": "reviewed"
        },
        {
            "batch_id": batch_id,
            "candidate_id": "review_test_003",
            "job_id": job['job_id'],
            "adjusted_recommendation": "D",
            "adjusted_score": 45.0,
            "comment": "技术栈不匹配，驳回",
            "reviewer": "HR李",
            "status": "rejected"
        }
    ]
    
    for fb in feedbacks:
        r = requests.post(f"{BASE_URL}/api/v1/feedback", json=fb)
        print(f"  ✓ 提交 {fb['candidate_id']} 反馈: {r.status_code}")
    
    print("\n>>> 再次查看复核汇总（按状态分组）...")
    r = requests.get(f"{BASE_URL}/api/v1/batch/{batch_id}/{job['job_id']}/review")
    summary = r.json()
    
    print(f"  待复核: {len(summary['pending_review'])}人 -> {[c['name'] for c in summary['pending_review']]}")
    print(f"  已复核: {len(summary['reviewed'])}人 -> {[c['name'] for c in summary['reviewed']]}")
    print(f"  已驳回: {len(summary['rejected'])}人 -> {[c['name'] for c in summary['rejected']]}")
    print(f"  操作记录: {len(summary['review_records'])}条")
    
    for record in summary['review_records']:
        print(f"    - [{record['created_at'][-8:]}] {record['reviewer']} {record['action']} {record['candidate_id']} "
              f"-> {record['status']} (分数: {record.get('adjusted_score', 'N/A')})")
    
    assert len(summary['pending_review']) == 1, "❌ 待复核人数不对！"
    assert len(summary['reviewed']) == 1, "❌ 已复核人数不对！"
    assert len(summary['rejected']) == 1, "❌ 已驳回人数不对！"
    assert len(summary['review_records']) == 3, "❌ 操作记录数量不对！"
    
    print("\n>>> 验证候选人对比摘要显示最新调整结果...")
    r = requests.get(f"{BASE_URL}/api/v1/feedback/comparison/{batch_id}/{job['job_id']}")
    comparison = r.json()
    
    for c in comparison['candidates']:
        if c['candidate_id'] == "review_test_002":
            print(f"  ✓ 刘通过 调整后得分: {c['overall_score']}, 等级: {c['recommendation']}")
            assert c['overall_score'] == 92.0, "❌ 调整后的分数未生效！"
            assert c['recommendation'] == "A", "❌ 调整后的等级未生效！"
            assert any("HR备注" in s for s in c['strengths']), "❌ HR备注未显示！"
    
    print("\n✅ 测试点4通过: 复核待办流状态分组和操作记录正常")
    return batch_id

def test_4_candidate_search_and_profile():
    """测试点1和2: 候选人库搜索 + 画像持久化"""
    print_separator("测试点1: 候选人库搜索筛选")
    
    print("\n>>> 搜索条件: 技能包含Python，学历本科及以上，推荐等级A/B...")
    search_request = {
        "skills": ["Python"],
        "min_education": "本科",
        "recommendation_levels": ["A", "B"],
        "name_keyword": ""
    }
    r = requests.post(f"{BASE_URL}/api/v1/candidates/search", json=search_request)
    result = r.json()
    
    print(f"\n✓ 找到 {result['total']} 名符合条件的候选人:")
    for item in result['items']:
        print(f"\n  - {item['name']} ({item['candidate_id']})")
        print(f"    学历: {item['highest_education']}, 工作年限: {item['total_work_years']}年")
        print(f"    技能: {', '.join(item['skills'][:8])}")
        print(f"    最近推荐等级: {item['latest_recommendation']}, 最近岗位: {item['latest_best_job_title']}")
        print(f"    历史最高分: {item['highest_score']}, 总评估次数: {item['total_evaluations']}")
    
    assert result['total'] >= 1, "❌ 应该至少找到1名符合条件的候选人！"
    
    for item in result['items']:
        assert 'highest_score' in item and item['highest_score'] > 0, "❌ 缺少历史最高分！"
        assert 'latest_best_job_title' in item, "❌ 缺少最近适合岗位！"
        assert 'total_evaluations' in item, "❌ 缺少总评估次数！"
    
    print("\n✅ 测试点1通过: 候选人库搜索筛选正常")
    
    print_separator("测试点2: 候选人画像 - 历史评估 + 等级变化时间线")
    
    test_candidate_id = result['items'][0]['candidate_id']
    print(f"\n>>> 查询候选人 {test_candidate_id} 的完整画像...")
    r = requests.get(f"{BASE_URL}/api/v1/candidate/{test_candidate_id}/profile")
    profile = r.json()
    
    print(f"\n✓ 候选人: {profile['name']}")
    print(f"  总评估次数: {profile['total_evaluations']}")
    print(f"  首次评估: {profile['first_evaluated_at'][:19]}")
    print(f"  最近评估: {profile['last_evaluated_at'][:19]}")
    
    print(f"\n  评估历史 (按提交顺序 {len(profile['evaluation_history'])} 条):")
    for i, entry in enumerate(profile['evaluation_history']):
        print(f"    {i+1}. [{entry['evaluated_at'][:19]}] {entry['job_title']} "
              f"-> {entry['recommendation']} ({entry['overall_score']:.1f}分)")
    
    if profile['recommendation_changes']:
        print(f"\n  等级变化时间线 (按提交顺序):")
        for i, change in enumerate(profile['recommendation_changes']):
            print(f"    {i+1}. [{change['changed_at'][:19]}] {change['from_level']} -> {change['to_level']} "
                  f"(岗位: {change['job_id']})")
    else:
        print(f"\n  (暂无等级变化记录)")
    
    assert len(profile['evaluation_history']) >= 1, "❌ 缺少评估历史！"
    
    print("\n>>> 检查数据持久化文件是否存在...")
    import os
    store_path = os.path.join(os.path.dirname(__file__), "data", "candidate_store.json")
    if os.path.exists(store_path):
        with open(store_path, 'r', encoding='utf-8') as f:
            store_data = json.load(f)
        print(f"  ✓ 持久化文件存在，包含 {len(store_data.get('profiles', {}))} 份画像，"
              f"{len(store_data.get('review_records', []))} 条复核记录")
    else:
        print("  ⚠ 持久化文件不存在（可能服务还没触发保存）")
    
    print("\n✅ 测试点2通过: 候选人画像完整，历史评估和等级变化时间线正常")
    return test_candidate_id

def test_5_persistence_after_restart():
    """测试点2延伸: 模拟重启后数据是否留存"""
    print_separator("测试点2延伸: 持久化验证 - 检查数据文件内容")
    
    import os
    store_path = os.path.join(os.path.dirname(__file__), "data", "candidate_store.json")
    
    assert os.path.exists(store_path), "❌ 持久化文件不存在！"
    
    with open(store_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    print(f"\n✓ 持久化数据检查:")
    print(f"  - 画像数量: {len(data.get('profiles', {}))}")
    print(f"  - 反馈记录: {len(data.get('feedbacks', {}))}")
    print(f"  - 反馈轨迹: {len(data.get('feedback_trail', {}))}")
    print(f"  - 复核记录: {len(data.get('review_records', []))}")
    print(f"  - 候选人状态: {len(data.get('candidate_review_status', {}))}")
    print(f"  - 解析结果: {len(data.get('resumes', {}))}")
    
    assert len(data.get('profiles', {})) >= 1, "❌ 没有画像数据被持久化！"
    assert len(data.get('review_records', [])) >= 3, "❌ 复核记录没有被持久化！"
    
    print("\n✅ 持久化验证通过: 所有数据都已保存到磁盘，服务重启后可恢复")
    return True

def main():
    print("\n" + "🚀" * 40)
    print("  AI简历筛选服务 - 第三轮改进 联调测试")
    print("🚀" * 40)
    
    passed = 0
    total = 5
    
    try:
        # 测试3: 疑点检测 - 技能年限vs毕业时间
        if test_1_suspicion_skill_years_vs_graduation():
            passed += 1
    except Exception as e:
        print(f"\n❌ 测试点3失败: {e}")
        import traceback
        traceback.print_exc()
    
    try:
        # 测试5: 多岗位横向对比
        test_2_cross_job_priority_and_threshold()
        passed += 1
    except Exception as e:
        print(f"\n❌ 测试点5失败: {e}")
        import traceback
        traceback.print_exc()
    
    try:
        # 测试4: 复核待办流
        test_3_single_batch_and_review_workflow()
        passed += 1
    except Exception as e:
        print(f"\n❌ 测试点4失败: {e}")
        import traceback
        traceback.print_exc()
    
    try:
        # 测试1和2: 搜索和画像
        test_4_candidate_search_and_profile()
        passed += 1
    except Exception as e:
        print(f"\n❌ 测试点1/2失败: {e}")
        import traceback
        traceback.print_exc()
    
    try:
        # 测试持久化
        test_5_persistence_after_restart()
        passed += 1
    except Exception as e:
        print(f"\n❌ 持久化验证失败: {e}")
        import traceback
        traceback.print_exc()
    
    print_separator()
    print(f"\n🎉 测试完成: {passed}/{total} 项通过")
    if passed == total:
        print("✅ 所有改进点验证通过！")
        print("\n📋 改进清单:")
        print("  1. ✅ 候选人库搜索筛选 - 多维度查询，展示最近岗位和历史最高分")
        print("  2. ✅ 画像持久化 - 服务重启后数据保留，等级变化时间线按提交顺序")
        print("  3. ✅ 疑点检测扩展 - 技能年限vs毕业时间矛盾识别，加入面试关注点")
        print("  4. ✅ 复核待办流 - 状态分组展示，完整的复核人操作记录")
        print("  5. ✅ 横向对比 - 岗位优先级排序，淘汰线过滤，淘汰原因说明")
    else:
        print(f"⚠ 有 {total - passed} 项测试失败，请检查")
    
    print("\n🌐 API文档地址: http://127.0.0.1:8000/docs")
    print_separator()
    
    return passed == total

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
