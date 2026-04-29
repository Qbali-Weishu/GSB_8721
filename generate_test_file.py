#!/usr/bin/env python3
"""
生成随机字符串测试文件
"""

import random
import string
import argparse


def random_string(min_len=5, max_len=15):
    """生成随机字符串"""
    length = random.randint(min_len, max_len)
    chars = string.ascii_letters + string.digits
    return ''.join(random.choice(chars) for _ in range(length))


def random_line_with_cols(num_cols=3):
    """生成带有多列的随机行，方便测试按列排序"""
    parts = [random_string() for _ in range(num_cols)]
    return ' '.join(parts)


def generate_test_file(output_path, num_lines=200000, use_cols=False):
    """生成测试文件"""
    print(f'生成测试文件: {output_path}')
    print(f'行数: {num_lines}')
    print(f'格式: {"多列" if use_cols else "单列"}')
    
    with open(output_path, 'w', encoding='utf-8') as f:
        for i in range(num_lines):
            if use_cols:
                line = random_line_with_cols()
            else:
                line = random_string()
            f.write(line + '\n')
            
            if (i + 1) % 10000 == 0:
                print(f'  已生成 {i + 1} 行...')
    
    print(f'完成! 文件已保存到: {output_path}')


def main():
    parser = argparse.ArgumentParser(description='生成随机字符串测试文件')
    parser.add_argument('-o', '--output', default='test_data.txt', help='输出文件路径')
    parser.add_argument('-n', '--num-lines', type=int, default=200000, help='生成的行数')
    parser.add_argument('-c', '--cols', action='store_true', help='生成多列格式(用空格分隔)')
    
    args = parser.parse_args()
    generate_test_file(args.output, args.num_lines, args.cols)


if __name__ == '__main__':
    main()
