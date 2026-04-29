#!/usr/bin/env python3
"""
外部排序工具 - 处理无法全部加载进内存的大文件排序
采用分块内排序再归并的方式
"""

import argparse
import os
import sys
import tempfile
import heapq
import re
from typing import Iterator, List, Tuple, Any, Callable


def parse_args():
    """解析命令行参数"""
    parser = argparse.ArgumentParser(
        description='外部排序工具 - 处理大文件排序'
    )
    parser.add_argument('-i', '--input', required=True, help='输入文件路径')
    parser.add_argument('-o', '--output', required=True, help='输出文件路径')
    parser.add_argument('-k', '--key', help='排序依据的列号(从1开始)或键提取表达式')
    parser.add_argument('-s', '--chunk-size', default='10000', help='分块大小，支持行数(如10000)或内存上限(如100M, 1G)')
    parser.add_argument('-t', '--temp-dir', help='临时目录')
    parser.add_argument('-r', '--reverse', action='store_true', help='逆序排序')
    parser.add_argument('-n', '--numeric', action='store_true', help='数值排序(默认字符串排序)')
    
    return parser.parse_args()


def parse_chunk_size(chunk_size_str: str) -> int:
    """解析分块大小，返回行数或字节数"""
    match = re.match(r'^(\d+)([KkMmGg])?$', chunk_size_str.strip())
    if not match:
        raise ValueError(f'无效的分块大小格式: {chunk_size_str}')
    
    num = int(match.group(1))
    unit = match.group(2)
    
    if unit is None:
        return num
    
    unit = unit.upper()
    if unit == 'K':
        return num * 1024
    elif unit == 'M':
        return num * 1024 * 1024
    elif unit == 'G':
        return num * 1024 * 1024 * 1024
    
    return num


def is_memory_limit(chunk_size: int) -> bool:
    """判断是否为内存限制(行数一般小于1000000，内存限制一般很大)"""
    return chunk_size > 1000000


def create_key_extractor(key_expr: str, numeric: bool = False) -> Callable[[str], Any]:
    """创建键提取函数"""
    if key_expr is None:
        if numeric:
            return lambda s: float(s.strip())
        return lambda s: s
    
    if key_expr.isdigit():
        col_idx = int(key_expr) - 1
        if numeric:
            return lambda s: float(s.split()[col_idx]) if s.split() else ''
        return lambda s: s.split()[col_idx] if s.split() else ''
    
    try:
        import ast
        tree = ast.parse(key_expr, mode='eval')
        code = compile(tree, '<string>', 'eval')
        if numeric:
            return lambda s: float(eval(code, {'line': s, 's': s}))
        return lambda s: eval(code, {'line': s, 's': s})
    except:
        return lambda s: s


def split_and_sort(
    input_path: str,
    temp_dir: str,
    chunk_size: int,
    key_extractor: Callable,
    reverse: bool = False
) -> List[str]:
    """
    分块读取、排序并写入临时文件
    返回临时文件路径列表
    """
    temp_files = []
    is_mem_limit = is_memory_limit(chunk_size)
    
    with open(input_path, 'r', encoding='utf-8', errors='ignore') as f:
        chunk = []
        current_size = 0
        
        for line in f:
            chunk.append(line)
            if is_mem_limit:
                current_size += len(line.encode('utf-8'))
                if current_size >= chunk_size:
                    temp_file = sort_and_write_chunk(chunk, temp_dir, key_extractor, reverse)
                    temp_files.append(temp_file)
                    chunk = []
                    current_size = 0
            else:
                if len(chunk) >= chunk_size:
                    temp_file = sort_and_write_chunk(chunk, temp_dir, key_extractor, reverse)
                    temp_files.append(temp_file)
                    chunk = []
        
        if chunk:
            temp_file = sort_and_write_chunk(chunk, temp_dir, key_extractor, reverse)
            temp_files.append(temp_file)
    
    return temp_files


def sort_and_write_chunk(
    chunk: List[str],
    temp_dir: str,
    key_extractor: Callable,
    reverse: bool = False
) -> str:
    """对块进行排序并写入临时文件"""
    chunk.sort(key=key_extractor, reverse=reverse)
    
    fd, temp_path = tempfile.mkstemp(dir=temp_dir, suffix='.tmp')
    os.close(fd)
    
    with open(temp_path, 'w', encoding='utf-8') as f:
        f.writelines(chunk)
    
    return temp_path


def merge_files(
    temp_files: List[str],
    output_path: str,
    key_extractor: Callable,
    reverse: bool = False
):
    """多路归并排序后的临时文件"""
    if not temp_files:
        open(output_path, 'w').close()
        return
    
    if len(temp_files) == 1:
        import shutil
        shutil.copy2(temp_files[0], output_path)
        return
    
    files = []
    heap = []
    
    for i, temp_path in enumerate(temp_files):
        f = open(temp_path, 'r', encoding='utf-8', errors='ignore')
        files.append(f)
        line = f.readline()
        if line:
            key = key_extractor(line)
            if reverse:
                heapq.heappush(heap, (_ReverseKey(key), i, line))
            else:
                heapq.heappush(heap, (key, i, line))
    
    with open(output_path, 'w', encoding='utf-8') as outf:
        while heap:
            if reverse:
                _, idx, line = heapq.heappop(heap)
            else:
                _, idx, line = heapq.heappop(heap)
            outf.write(line)
            
            next_line = files[idx].readline()
            if next_line:
                next_key = key_extractor(next_line)
                if reverse:
                    heapq.heappush(heap, (_ReverseKey(next_key), idx, next_line))
                else:
                    heapq.heappush(heap, (next_key, idx, next_line))
    
    for f in files:
        f.close()


class _ReverseKey:
    """用于逆序排序的包装类"""
    __slots__ = ['key']
    
    def __init__(self, key):
        self.key = key
    
    def __lt__(self, other):
        return self.key > other.key
    
    def __eq__(self, other):
        return self.key == other.key


def cleanup_temp_files(temp_files: List[str]):
    """清理临时文件"""
    for temp_path in temp_files:
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except:
            pass


def main():
    args = parse_args()
    
    input_path = os.path.abspath(args.input)
    output_path = os.path.abspath(args.output)
    temp_dir = args.temp_dir
    
    if not os.path.exists(input_path):
        print(f'错误: 输入文件不存在: {input_path}', file=sys.stderr)
        sys.exit(1)
    
    if temp_dir and not os.path.exists(temp_dir):
        os.makedirs(temp_dir, exist_ok=True)
    
    chunk_size = parse_chunk_size(args.chunk_size)
    key_extractor = create_key_extractor(args.key, args.numeric)
    
    print(f'输入文件: {input_path}')
    print(f'输出文件: {output_path}')
    print(f'分块大小: {args.chunk_size}')
    print(f'临时目录: {temp_dir or "系统默认"}')
    print(f'排序方式: {"数值" if args.numeric else "字符串"} {"逆序" if args.reverse else "顺序"}')
    print()
    
    print('步骤1: 分块读取并排序...')
    temp_files = split_and_sort(
        input_path,
        temp_dir,
        chunk_size,
        key_extractor,
        args.reverse
    )
    print(f'  生成 {len(temp_files)} 个临时文件')
    
    print('步骤2: 多路归并...')
    merge_files(temp_files, output_path, key_extractor, args.reverse)
    print('  归并完成')
    
    print('步骤3: 清理临时文件...')
    cleanup_temp_files(temp_files)
    print('  完成')
    
    print()
    print(f'排序完成! 输出文件: {output_path}')


if __name__ == '__main__':
    main()
