#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 arena-ai-leaderboards 的最新数据同步到本站仓库。

为什么要这个脚本：
  arena 仓库超过 jsDelivr 的 50 MB 上限，整个仓库都不给服务，
  所以页面只能读本站仓库里的镜像；而 arena 的 Actions 只提交它自己，
  从来不写本站仓库 —— 没有这个脚本，页面上的数据会永远停在镜像那天。

只搬「最新一天」：
  data/latest.json + data/<date>/            （Arena，26 个榜）
  ai-leaderboards/assets/data-aa/latest.json + .../<date>/   （Artificial Analysis，12 个榜）
  外加用 data/<date>/_index.json 重建 data/boot.json（页面首屏用）

在 GitHub Actions 里跑，不依赖本地网络。
"""

import json
import os
import shutil
import sys
import urllib.error
import urllib.request

ARENA = os.environ.get('ARENA_REPO', 'lamp23333/arena-ai-leaderboards')
TOKEN = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN') or ''
# 数据在 arena 仓库的 data 分支（那边永远只有 1 个提交），不在 main
API = 'https://api.github.com/repos/' + ARENA

H = {'User-Agent': 'sync-data', 'Accept': 'application/vnd.github+json'}
if TOKEN:
    H['Authorization'] = 'Bearer ' + TOKEN

CHANGED = []


def api(path):
    req = urllib.request.Request(API + path, headers=H)
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.loads(resp.read().decode('utf-8'))


def raw(path):
    req = urllib.request.Request(API + '/contents/' + path + '?ref=data',
                                 headers=dict(H, Accept='application/vnd.github.raw'))
    with urllib.request.urlopen(req, timeout=180) as resp:
        return resp.read()


def save(dest, data):
    d = os.path.dirname(dest)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    old = b''
    if os.path.exists(dest):
        old = open(dest, 'rb').read()
    if old != data:
        open(dest, 'wb').write(data)
        CHANGED.append(dest)


def prune(local_dir, keep_date):
    """只保留最新一天，避免仓库无限增长"""
    if not os.path.isdir(local_dir):
        return
    for name in sorted(os.listdir(local_dir)):
        p = os.path.join(local_dir, name)
        if os.path.isdir(p) and name != keep_date:
            shutil.rmtree(p)
            CHANGED.append(p + '/ (removed)')


def copy_tree(remote_dir, remote_rel, local_dir, local_rel):
    """递归复制目录（含 all/ 子目录 —— 页面切「分类」时读的是 <date>/all/<slug>.json，
    早期版本只 copy 「文件」，把 all/ 漏了，导致除「综合」以外的分类全部 404）。"""
    entries = api('/contents/%s/%s?ref=data' % (remote_dir, remote_rel))
    n = 0
    for e in entries:
        rel = remote_rel + '/' + e['name']
        if e['type'] == 'dir':
            n += copy_tree(remote_dir, rel, local_dir, local_rel + '/' + e['name'])
        else:
            save(os.path.join(local_dir, local_rel, e['name']),
                 raw('%s/%s' % (remote_dir, rel)))
            n += 1
    return n


def sync_set(remote_dir, local_dir, rebuild_boot=False):
    lb = raw(remote_dir + '/latest.json')
    date = json.loads(lb.decode('utf-8'))['date']
    print('%s -> date=%s' % (remote_dir, date))

    save(os.path.join(local_dir, 'latest.json'), lb)
    prune(local_dir, date)

    n = copy_tree(remote_dir, date, local_dir, date)
    print('  files: %d' % n)

    if rebuild_boot:
        idx = json.loads(raw('%s/%s/_index.json' % (remote_dir, date)).decode('utf-8'))
        boot = {'date': date, 'leaderboards': idx.get('leaderboards', {})}
        # 与现有 boot.json 一致：紧凑分隔符、不转义中文
        save(os.path.join(local_dir, 'boot.json'),
             json.dumps(boot, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
        print('  boot.json rebuilt (%d boards)' % len(boot['leaderboards']))


def build_api_v1():
    """稳定入口：api/v1/ 只放最新一天，路径里不带日期。
         - api/v1/index.json           目录（两家榜的 date + boards）
         - api/v1/arena/<slug>.json     Arena 总榜（= data/<date>/<slug>.json 的原样副本）
         - api/v1/aa/<slug>.json        Artificial Analysis 榜
       历史策略与 data/ 一致：只留最新一天，旧文件随 prune 一起清掉。
       （分类切片 all/ 体积 9 MB/天，不进 api/v1）"""
    API = 'api/v1'
    arena = {}
    aa = {}
    arena_date = json.loads(open('data/latest.json', encoding='utf-8').read())['date']
    idx = json.loads(open('data/%s/_index.json' % arena_date, encoding='utf-8').read())
    arena['date'] = arena_date
    arena['boards'] = []
    for slug, meta in sorted(idx.get('leaderboards', {}).items()):
        arena['boards'].append({
            'slug': slug,
            'publish_date': meta.get('publish_date'),
            'count': meta.get('model_count') or meta.get('rows') or 0,
            'categories': meta.get('category_list') or ['overall'],
            'url': 'https://www.valency.cn/%s/arena/%s.json' % (API, slug),
        })
        save('%s/arena/%s.json' % (API, slug), open('data/%s/%s.json' % (arena_date, slug), 'rb').read())

    aa_lat = json.loads(open('ai-leaderboards/assets/data-aa/latest.json', encoding='utf-8').read())
    aa_date = aa_lat.get('date') or ''
    aa['date'] = aa_date
    aa['boards'] = []
    for b in aa_lat.get('boards', []):
        slug = b.get('slug')
        aa['boards'].append({
            'slug': slug,
            'label': b.get('label'),
            'score_label': b.get('score_label'),
            'count': b.get('count'),
            'columns': b.get('columns'),
            'url': 'https://www.valency.cn/%s/aa/%s.json' % (API, slug),
        })
        save('%s/aa/%s.json' % (API, slug), open('ai-leaderboards/assets/data-aa/%s/%s.json' % (aa_date, slug), 'rb').read())

    # ---- 单天完整数据：按分类切片，api/v1/arena/<slug>/<category>.json ----
    #   来源 data/<date>/all/<slug>.json（models 里带 category 字段）
    #   overall 也有单独文件，schema 与 api/v1/arena/<slug>.json 一致
    cat_counts = {}
    for slug in [b['slug'] for b in arena['boards']]:
        p = 'data/%s/all/%s.json' % (arena_date, slug)
        if not os.path.exists(p):
            continue
        d = json.loads(open(p, encoding='utf-8').read())
        models = d.get('models') or []
        cats = sorted({m.get('category') for m in models if m.get('category')})
        cat_counts[slug] = cats
        for cat in cats:
            sub = []
            for m in models:
                if m.get('category') != cat:
                    continue
                mm = dict(m)
                mm.pop('category', None)
                sub.append(mm)
            meta = {
                'leaderboard': slug, 'category': cat,
                'source_url': d.get('meta', {}).get('source_url'),
                'fetched_at': d.get('meta', {}).get('fetched_at'),
                'last_updated': d.get('meta', {}).get('last_updated'),
                'model_count': len(sub),
            }
            save('%s/arena/%s/%s.json' % (API, slug, cat),
                 json.dumps({'meta': meta, 'models': sub}, ensure_ascii=False, indent=2).encode('utf-8'))
    for b in arena['boards']:
        b['category_count'] = len(cat_counts.get(b['slug'], []))
        b['category_url'] = 'https://www.valency.cn/%s/arena/%s/<category>.json' % (API, b['slug'])

    index = {'updated': idx.get('fetched_at'), 'arena': arena, 'aa': aa}
    save('%s/index.json' % API, json.dumps(index, ensure_ascii=False, indent=2).encode('utf-8'))

    # 清掉已经不存在的榜（改名/下线）
    keep = {'arena': {b['slug'] for b in arena['boards']},
            'aa': {b['slug'] for b in aa['boards']}}
    for group, names in keep.items():
        d = '%s/%s' % (API, group)
        if os.path.isdir(d):
            for fn in sorted(os.listdir(d)):
                fp = os.path.join(d, fn)
                if os.path.isdir(fp):
                    if fn not in names:
                        shutil.rmtree(fp)
                        CHANGED.append(fp + '/ (removed)')
                    continue
                if fn.endswith('.json') and fn[:-5] not in names:
                    os.remove(fp)
                    CHANGED.append(fp + ' (removed)')
    print('api/v1: arena %d boards, aa %d boards' % (len(arena['boards']), len(aa['boards'])))


def main():
    sync_set('data', 'data', rebuild_boot=True)
    sync_set('data-aa', 'ai-leaderboards/assets/data-aa')
    build_api_v1()

    if CHANGED:
        print('\n有变化 %d 处：' % len(CHANGED))
        for c in CHANGED[:40]:
            print('  ' + c)
        return 0
    print('\n数据已是最新，无需提交')
    return 0


if __name__ == '__main__':
    sys.exit(main())