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
import shutil
from typing import Iterator, List, Tuple, Any, Callable, Optional
from dataclasses import dataclass
from enum import Enum


class ChunkSizeType(Enum):
    LINES = 'lines'
    BYTES = 'bytes'


@dataclass
class ChunkSize:
    value: int
    size_type: ChunkSizeType


DEFAULT_MAX_OPEN_FILES = 100
INF = float('inf')
NINF = float('-inf')


def parse_args():
    """解析命令行参数"""
    parser = argparse.ArgumentParser(
        description='外部排序工具 - 处理大文件排序'
    )
    parser.add_argument('-i', '--input', required=True, help='输入文件路径')
    parser.add_argument('-o', '--output', required=True, help='输出文件路径')
    parser.add_argument('-k', '--key', help='排序依据的列号(从1开始)或键提取表达式')
    parser.add_argument('-s', '--chunk-size', default='10000', 
                        help='分块大小，支持行数(如10000)或内存上限(如100K, 50M, 2G)。'
                             '纯数字表示行数，带K/M/G后缀表示字节数')
    parser.add_argument('-t', '--temp-dir', help='临时目录')
    parser.add_argument('-r', '--reverse', action='store_true', help='逆序排序')
    parser.add_argument('-n', '--numeric', action='store_true', help='数值排序(默认字符串排序)')
    parser.add_argument('--max-open-files', type=int, default=DEFAULT_MAX_OPEN_FILES,
                        help=f'归并时最大同时打开的文件数(默认: {DEFAULT_MAX_OPEN_FILES})')
    parser.add_argument('--nan-last', action='store_true', 
                        help='数值排序时，无法转换为数值的行放在最后(默认放在最前)')
    
    return parser.parse_args()


def parse_chunk_size(chunk_size_str: str) -> ChunkSize:
    """
    解析分块大小
    纯数字 -> 行数
    带K/M/G后缀 -> 字节数
    """
    chunk_size_str = chunk_size_str.strip()
    
    match = re.match(r'^(\d+)([KkMmGg])$', chunk_size_str)
    if match:
        num = int(match.group(1))
        unit = match.group(2).upper()
        
        if unit == 'K':
            bytes_val = num * 1024
        elif unit == 'M':
            bytes_val = num * 1024 * 1024
        elif unit == 'G':
            bytes_val = num * 1024 * 1024 * 1024
        else:
            bytes_val = num
        
        return ChunkSize(value=bytes_val, size_type=ChunkSizeType.BYTES)
    
    if chunk_size_str.isdigit():
        return ChunkSize(value=int(chunk_size_str), size_type=ChunkSizeType.LINES)
    
    raise ValueError(f'无效的分块大小格式: {chunk_size_str}。'
                     f'支持格式: 纯数字(行数) 或 数字+K/M/G(字节数)')


def safe_numeric_key(value: str, nan_last: bool = False) -> Tuple[float, str]:
    """
    安全的数值键提取
    返回 (数值优先级, 原始字符串)，用于排序
    无法转换为数值时：
    - nan_last=False: 使用 -inf，排在最前面
    - nan_last=True: 使用 +inf，排在最后面
    """
    try:
        return (float(value), value)
    except (ValueError, TypeError):
        if nan_last:
            return (INF, value)
        else:
            return (NINF, value)


def create_key_extractor(
    key_expr: Optional[str], 
    numeric: bool = False,
    nan_last: bool = False
) -> Callable[[str], Any]:
    """
    创建键提取函数
    处理所有可能的异常情况，确保不会崩溃
    """
    if key_expr is None:
        if numeric:
            def extractor(s: str) -> Any:
                stripped = s.strip()
                return safe_numeric_key(stripped, nan_last)
            return extractor
        else:
            return lambda s: s
    
    if key_expr.isdigit():
        col_idx = int(key_expr) - 1
        if numeric:
            def extractor(s: str) -> Any:
                parts = s.split()
                if col_idx < len(parts):
                    return safe_numeric_key(parts[col_idx], nan_last)
                return safe_numeric_key('', nan_last)
            return extractor
        else:
            def extractor(s: str) -> Any:
                parts = s.split()
                if col_idx < len(parts):
                    return parts[col_idx]
                return ''
            return extractor
    
    try:
        import ast
        tree = ast.parse(key_expr, mode='eval')
        code = compile(tree, '<string>', 'eval')
        
        if numeric:
            def extractor(s: str) -> Any:
                try:
                    result = eval(code, {'line': s, 's': s})
                    return safe_numeric_key(str(result), nan_last)
                except:
                    return safe_numeric_key('', nan_last)
            return extractor
        else:
            def extractor(s: str) -> Any:
                try:
                    result = eval(code, {'line': s, 's': s})
                    return str(result)
                except:
                    return s
            return extractor
    except:
        return lambda s: s


def split_and_sort(
    input_path: str,
    temp_dir: str,
    chunk_size: ChunkSize,
    key_extractor: Callable,
    reverse: bool = False
) -> List[str]:
    """
    分块读取、排序并写入临时文件
    返回临时文件路径列表
    """
    temp_files = []
    
    with open(input_path, 'r', encoding='utf-8', errors='ignore') as f:
        chunk = []
        current_bytes = 0
        
        for line in f:
            chunk.append(line)
            
            if chunk_size.size_type == ChunkSizeType.BYTES:
                current_bytes += len(line.encode('utf-8'))
                if current_bytes >= chunk_size.value:
                    temp_file = sort_and_write_chunk(chunk, temp_dir, key_extractor, reverse)
                    temp_files.append(temp_file)
                    chunk = []
                    current_bytes = 0
            else:
                if len(chunk) >= chunk_size.value:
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
    try:
        chunk.sort(key=key_extractor, reverse=reverse)
    except Exception as e:
        print(f'警告: 排序时出现异常，使用字符串排序作为备用: {e}', file=sys.stderr)
        chunk.sort(reverse=reverse)
    
    fd, temp_path = tempfile.mkstemp(dir=temp_dir, suffix='.tmp')
    os.close(fd)
    
    with open(temp_path, 'w', encoding='utf-8') as f:
        f.writelines(chunk)
    
    return temp_path


def merge_two_files(
    file1: str,
    file2: str,
    output_path: str,
    key_extractor: Callable,
    reverse: bool = False
):
    """归并两个有序文件"""
    f1 = open(file1, 'r', encoding='utf-8', errors='ignore')
    f2 = open(file2, 'r', encoding='utf-8', errors='ignore')
    
    line1 = f1.readline()
    line2 = f2.readline()
    
    with open(output_path, 'w', encoding='utf-8') as outf:
        while line1 and line2:
            try:
                key1 = key_extractor(line1)
                key2 = key_extractor(line2)
                
                if reverse:
                    if key1 >= key2:
                        outf.write(line1)
                        line1 = f1.readline()
                    else:
                        outf.write(line2)
                        line2 = f2.readline()
                else:
                    if key1 <= key2:
                        outf.write(line1)
                        line1 = f1.readline()
                    else:
                        outf.write(line2)
                        line2 = f2.readline()
            except Exception as e:
                if reverse:
                    if line1 >= line2:
                        outf.write(line1)
                        line1 = f1.readline()
                    else:
                        outf.write(line2)
                        line2 = f2.readline()
                else:
                    if line1 <= line2:
                        outf.write(line1)
                        line1 = f1.readline()
                    else:
                        outf.write(line2)
                        line2 = f2.readline()
        
        while line1:
            outf.write(line1)
            line1 = f1.readline()
        
        while line2:
            outf.write(line2)
            line2 = f2.readline()
    
    f1.close()
    f2.close()


def merge_files_batch(
    temp_files: List[str],
    output_path: str,
    key_extractor: Callable,
    reverse: bool = False,
    max_open_files: int = DEFAULT_MAX_OPEN_FILES,
    temp_dir: Optional[str] = None
) -> List[str]:
    """
    多路归并排序后的临时文件
    限制同时打开的文件数量，超过时采用分批归并策略
    
    返回新的临时文件列表（如果还需要继续归并），或空列表（已完成最终归并）
    """
    if not temp_files:
        open(output_path, 'w').close()
        return []
    
    if len(temp_files) == 1:
        shutil.copy2(temp_files[0], output_path)
        return []
    
    if len(temp_files) <= max_open_files:
        _merge_files_direct(temp_files, output_path, key_extractor, reverse)
        return []
    
    new_temp_files = []
    batch_size = max_open_files
    
    for i in range(0, len(temp_files), batch_size):
        batch = temp_files[i:i + batch_size]
        if len(batch) == 1:
            new_temp_files.append(batch[0])
            continue
        
        fd, merged_path = tempfile.mkstemp(dir=temp_dir, suffix='.merged.tmp')
        os.close(fd)
        
        _merge_files_direct(batch, merged_path, key_extractor, reverse)
        
        for f in batch:
            try:
                if os.path.exists(f):
                    os.remove(f)
            except:
                pass
        
        new_temp_files.append(merged_path)
    
    return new_temp_files


def _merge_files_direct(
    temp_files: List[str],
    output_path: str,
    key_extractor: Callable,
    reverse: bool = False
):
    """直接多路归并（文件数较少时使用）"""
    if not temp_files:
        open(output_path, 'w').close()
        return
    
    if len(temp_files) == 1:
        shutil.copy2(temp_files[0], output_path)
        return
    
    files = []
    heap = []
    
    for i, temp_path in enumerate(temp_files):
        try:
            f = open(temp_path, 'r', encoding='utf-8', errors='ignore')
            files.append(f)
            line = f.readline()
            if line:
                try:
                    key = key_extractor(line)
                    if reverse:
                        heapq.heappush(heap, (_ReverseKey(key), i, line))
                    else:
                        heapq.heappush(heap, (key, i, line))
                except Exception as e:
                    if reverse:
                        heapq.heappush(heap, (_ReverseKey(line), i, line))
                    else:
                        heapq.heappush(heap, (line, i, line))
        except Exception as e:
            print(f'警告: 无法打开临时文件 {temp_path}: {e}', file=sys.stderr)
    
    with open(output_path, 'w', encoding='utf-8') as outf:
        while heap:
            try:
                if reverse:
                    _, idx, line = heapq.heappop(heap)
                else:
                    _, idx, line = heapq.heappop(heap)
                outf.write(line)
                
                if idx < len(files):
                    next_line = files[idx].readline()
                    if next_line:
                        try:
                            next_key = key_extractor(next_line)
                            if reverse:
                                heapq.heappush(heap, (_ReverseKey(next_key), idx, next_line))
                            else:
                                heapq.heappush(heap, (next_key, idx, next_line))
                        except:
                            if reverse:
                                heapq.heappush(heap, (_ReverseKey(next_line), idx, next_line))
                            else:
                                heapq.heappush(heap, (next_line, idx, next_line))
            except Exception as e:
                print(f'警告: 归并过程中出现异常: {e}', file=sys.stderr)
                continue
    
    for f in files:
        try:
            f.close()
        except:
            pass


class _ReverseKey:
    """用于逆序排序的包装类"""
    __slots__ = ['key']
    
    def __init__(self, key):
        self.key = key
    
    def __lt__(self, other):
        try:
            return self.key > other.key
        except:
            return str(self.key) > str(other.key)
    
    def __eq__(self, other):
        try:
            return self.key == other.key
        except:
            return str(self.key) == str(other.key)


def cleanup_temp_files(temp_files: List[str]):
    """清理临时文件"""
    for temp_path in temp_files:
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except Exception as e:
            print(f'警告: 无法删除临时文件 {temp_path}: {e}', file=sys.stderr)


def external_sort(
    input_path: str,
    output_path: str,
    chunk_size: ChunkSize,
    key_extractor: Callable,
    reverse: bool = False,
    temp_dir: Optional[str] = None,
    max_open_files: int = DEFAULT_MAX_OPEN_FILES
) -> bool:
    """
    执行外部排序的主函数
    包含完整的异常处理和临时文件清理
    
    返回: 是否成功
    """
    temp_files = []
    intermediate_files = []
    
    try:
        print('步骤1: 分块读取并排序...')
        temp_files = split_and_sort(
            input_path,
            temp_dir,
            chunk_size,
            key_extractor,
            reverse
        )
        print(f'  生成 {len(temp_files)} 个临时文件')
        
        print('步骤2: 多路归并...')
        current_files = temp_files.copy()
        iteration = 1
        
        while current_files:
            if len(current_files) <= max_open_files:
                _merge_files_direct(current_files, output_path, key_extractor, reverse)
                print(f'  最终归并完成')
                break
            else:
                print(f'  第 {iteration} 批归并: {len(current_files)} 个文件 -> ', end='')
                
                new_temp_files = []
                batch_size = max_open_files
                
                for i in range(0, len(current_files), batch_size):
                    batch = current_files[i:i + batch_size]
                    if len(batch) == 1:
                        new_temp_files.append(batch[0])
                        continue
                    
                    fd, merged_path = tempfile.mkstemp(dir=temp_dir, suffix='.merged.tmp')
                    os.close(fd)
                    intermediate_files.append(merged_path)
                    
                    _merge_files_direct(batch, merged_path, key_extractor, reverse)
                    new_temp_files.append(merged_path)
                
                for f in current_files:
                    if f not in new_temp_files:
                        try:
                            if os.path.exists(f):
                                os.remove(f)
                        except:
                            pass
                
                current_files = new_temp_files
                print(f'{len(current_files)} 个文件')
                iteration += 1
        
        print('  归并完成')
        
        print('步骤3: 清理临时文件...')
        cleanup_temp_files(temp_files)
        cleanup_temp_files(intermediate_files)
        print('  完成')
        
        return True
        
    except Exception as e:
        print(f'\n错误: 排序过程中出现异常: {e}', file=sys.stderr)
        import traceback
        traceback.print_exc()
        
        print('\n正在清理临时文件...', file=sys.stderr)
        cleanup_temp_files(temp_files)
        cleanup_temp_files(intermediate_files)
        print('临时文件已清理', file=sys.stderr)
        
        return False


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
    
    try:
        chunk_size = parse_chunk_size(args.chunk_size)
    except ValueError as e:
        print(f'错误: {e}', file=sys.stderr)
        sys.exit(1)
    
    key_extractor = create_key_extractor(args.key, args.numeric, args.nan_last)
    
    print(f'输入文件: {input_path}')
    print(f'输出文件: {output_path}')
    print(f'分块大小: {args.chunk_size} ({chunk_size.size_type.value})')
    print(f'临时目录: {temp_dir or "系统默认"}')
    print(f'最大同时打开文件数: {args.max_open_files}')
    print(f'排序方式: {"数值" if args.numeric else "字符串"} {"逆序" if args.reverse else "顺序"}')
    if args.numeric:
        print(f'无效数值处理: {"放在最后" if args.nan_last else "放在最前"}')
    print()
    
    success = external_sort(
        input_path=input_path,
        output_path=output_path,
        chunk_size=chunk_size,
        key_extractor=key_extractor,
        reverse=args.reverse,
        temp_dir=temp_dir,
        max_open_files=args.max_open_files
    )
    
    if success:
        print()
        print(f'排序完成! 输出文件: {output_path}')
        sys.exit(0)
    else:
        print()
        print('排序失败!', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
