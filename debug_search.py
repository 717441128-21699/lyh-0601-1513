import requests
import json
import sys

BASE_URL = "http://127.0.0.1:8000"

def debug_search():
    print("=== 调试搜索问题 ===")
    
    # 先查看所有profile
    print("\n1. 查看所有候选人画像:")
    store_path = r"d:\trae-bz\TraeProjects\1513\data\candidate_store.json"
    with open(store_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    print(f"  Profiles数量: {len(data.get('profiles', {}))}")
    for cid, profile in data['profiles'].items():
        print(f"\n  - {cid}: {profile['name']}")
        print(f"    最高学历: {profile.get('latest_resume', {}).get('highest_education')}")
        print(f"    技能: {profile.get('latest_resume', {}).get('skills', [])}")
        if profile['evaluation_history']:
            latest = profile['evaluation_history'][-1]
            print(f"    最近推荐等级: {latest['recommendation']}")
            print(f"    最近岗位: {latest['job_title']}")
    
    # 检查resumes
    print(f"\n  Resumes数量: {len(data.get('resumes', {}))}")
    for cid, resume in data['resumes'].items():
        print(f"  - {cid}: 技能={resume.get('skills', [])}, 学历={resume.get('highest_education')}")
    
    # 调用搜索接口
    print("\n2. 调用搜索接口:")
    search_request = {
        "skills": ["Python"],
        "min_education": "本科",
        "recommendation_levels": ["A", "B"],
        "name_keyword": ""
    }
    print(f"  搜索条件: {search_request}")
    
    r = requests.post(f"{BASE_URL}/api/v1/candidates/search", json=search_request)
    print(f"  状态码: {r.status_code}")
    if r.status_code == 200:
        result = r.json()
        print(f"  找到 {result['total']} 人")
        for item in result['items']:
            print(f"    - {item['name']}: 等级={item['latest_recommendation']}, 学历={item['highest_education']}, 技能={item['skills'][:5]}")
    else:
        print(f"  错误: {r.text}")

if __name__ == "__main__":
    debug_search()
