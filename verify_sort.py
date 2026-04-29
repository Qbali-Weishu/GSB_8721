#!/usr/bin/env python3
"""
验证排序结果
1. 检查文件是否整体有序
2. 与系统sort命令结果对比
"""

import os
import sys
import argparse
import subprocess


def check_ordered(file_path, reverse=False, numeric=False):
    """检查文件是否有序"""
    print(f'检查文件有序性: {file_path}')
    
    prev_line = None
    line_num = 0
    
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            line_num += 1
            line_stripped = line.rstrip('\n')
            
            if prev_line is not None:
                if numeric:
                    try:
                        prev_val = float(prev_line)
                        curr_val = float(line_stripped)
                        if reverse:
                            if curr_val > prev_val:
                                print(f'  错误: 第 {line_num} 行无序')
                                print(f'    前一行: {prev_line}')
                                print(f'    当前行: {line_stripped}')
                                return False
                        else:
                            if curr_val < prev_val:
                                print(f'  错误: 第 {line_num} 行无序')
                                print(f'    前一行: {prev_line}')
                                print(f'    当前行: {line_stripped}')
                                return False
                    except ValueError:
                        if reverse:
                            if line_stripped > prev_line:
                                print(f'  错误: 第 {line_num} 行无序')
                                print(f'    前一行: {prev_line}')
                                print(f'    当前行: {line_stripped}')
                                return False
                        else:
                            if line_stripped < prev_line:
                                print(f'  错误: 第 {line_num} 行无序')
                                print(f'    前一行: {prev_line}')
                                print(f'    当前行: {line_stripped}')
                                return False
                else:
                    if reverse:
                        if line_stripped > prev_line:
                            print(f'  错误: 第 {line_num} 行无序')
                            print(f'    前一行: {prev_line}')
                            print(f'    当前行: {line_stripped}')
                            return False
                    else:
                        if line_stripped < prev_line:
                            print(f'  错误: 第 {line_num} 行无序')
                            print(f'    前一行: {prev_line}')
                            print(f'    当前行: {line_stripped}')
                            return False
            
            prev_line = line_stripped
    
    print(f'  文件有序! 共 {line_num} 行')
    return True


def compare_with_system_sort(input_path, output_path, reverse=False, numeric=False):
    """
    使用系统sort命令排序，然后对比结果
    返回是否一致
    """
    system_sorted = output_path + '.system_sort'
    
    print(f'\n使用系统sort命令排序...')
    print(f'  输入: {input_path}')
    print(f'  输出: {system_sorted}')
    
    cmd = ['sort']
    if reverse:
        cmd.append('-r')
    if numeric:
        cmd.append('-n')
    cmd.extend(['-o', system_sorted, input_path])
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        print(f'  系统sort完成')
    except subprocess.CalledProcessError as e:
        print(f'  系统sort执行失败: {e}')
        print(f'  stderr: {e.stderr}')
        return False
    
    print(f'\n对比排序结果...')
    print(f'  外部排序结果: {output_path}')
    print(f'  系统sort结果: {system_sorted}')
    
    with open(output_path, 'r', encoding='utf-8', errors='ignore') as f1:
        with open(system_sorted, 'r', encoding='utf-8', errors='ignore') as f2:
            line_num = 0
            while True:
                line1 = f1.readline()
                line2 = f2.readline()
                line_num += 1
                
                if not line1 and not line2:
                    print(f'  结果一致! 共对比 {line_num - 1} 行')
                    return True
                
                if not line1 or not line2:
                    print(f'  错误: 文件行数不一致')
                    print(f'    外部排序行: {repr(line1) if line1 else "EOF"}')
                    print(f'    系统sort行: {repr(line2) if line2 else "EOF"}')
                    return False
                
                if line1 != line2:
                    print(f'  错误: 第 {line_num} 行内容不一致')
                    print(f'    外部排序: {repr(line1.rstrip())}')
                    print(f'    系统sort: {repr(line2.rstrip())}')
                    return False
    
    return True


def count_lines(file_path):
    """统计文件行数"""
    count = 0
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        for _ in f:
            count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description='验证排序结果')
    parser.add_argument('-i', '--input', required=True, help='原始输入文件路径')
    parser.add_argument('-o', '--output', required=True, help='外部排序输出文件路径')
    parser.add_argument('-r', '--reverse', action='store_true', help='逆序排序')
    parser.add_argument('-n', '--numeric', action='store_true', help='数值排序')
    
    args = parser.parse_args()
    
    input_path = args.input
    output_path = args.output
    
    if not os.path.exists(input_path):
        print(f'错误: 输入文件不存在: {input_path}')
        sys.exit(1)
    
    if not os.path.exists(output_path):
        print(f'错误: 输出文件不存在: {output_path}')
        sys.exit(1)
    
    print('=' * 60)
    print('验证排序结果')
    print('=' * 60)
    
    input_lines = count_lines(input_path)
    output_lines = count_lines(output_path)
    print(f'\n文件行数统计:')
    print(f'  输入文件: {input_lines} 行')
    print(f'  输出文件: {output_lines} 行')
    
    if input_lines != output_lines:
        print(f'  警告: 行数不一致!')
    else:
        print(f'  行数一致 ✓')
    
    print('\n' + '-' * 60)
    
    if not check_ordered(output_path, args.reverse, args.numeric):
        print('\n验证失败: 文件无序')
        sys.exit(1)
    
    print('\n' + '-' * 60)
    
    if not compare_with_system_sort(input_path, output_path, args.reverse, args.numeric):
        print('\n验证失败: 与系统sort结果不一致')
        sys.exit(1)
    
    print('\n' + '=' * 60)
    print('所有验证通过! ✓')
    print('=' * 60)


if __name__ == '__main__':
    main()
