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
    req = urllib.request.Request(API + '/contents/' + path + '?ref=main',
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
    entries = api('/contents/%s/%s?ref=main' % (remote_dir, remote_rel))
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


def main():
    sync_set('data', 'data', rebuild_boot=True)
    sync_set('data-aa', 'ai-leaderboards/assets/data-aa')

    if CHANGED:
        print('\n有变化 %d 处：' % len(CHANGED))
        for c in CHANGED[:40]:
            print('  ' + c)
        return 0
    print('\n数据已是最新，无需提交')
    return 0


if __name__ == '__main__':
    sys.exit(main())