"""
Script to generate combined pydoc documentation for all pipeline modules.
Uses AST parsing to extract docstrings without importing modules (avoids dependency issues).
"""

import ast
import inspect
import sys
import os
from pathlib import Path
from datetime import datetime
import pydoc

def extract_module_docstring(file_path):
    """Extract module docstring from source file."""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            source = f.read()
        
        tree = ast.parse(source)
        
        # Get module docstring
        if ast.get_docstring(tree):
            return ast.get_docstring(tree)
        return None
    except Exception as e:
        return f"Error extracting docstring: {str(e)}"

def extract_class_docstring(file_path, class_name):
    """Extract class docstring from source file."""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            source = f.read()
        
        tree = ast.parse(source)
        
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == class_name:
                return ast.get_docstring(node)
        return None
    except Exception as e:
        return f"Error extracting docstring: {str(e)}"

def extract_function_docstring(file_path, function_name):
    """Extract function docstring from source file."""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            source = f.read()
        
        tree = ast.parse(source)
        
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == function_name:
                return ast.get_docstring(node)
        return None
    except Exception as e:
        return f"Error extracting docstring: {str(e)}"

def parse_python_file(file_path):
    """Parse Python file and extract classes, functions, and docstrings."""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            source = f.read()
        
        tree = ast.parse(source)
        
        module_info = {
            'module_docstring': ast.get_docstring(tree),
            'classes': [],
            'functions': []
        }
        
        # Track functions inside classes
        functions_in_classes = set()
        
        # First pass: collect classes and their methods
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                methods = []
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        functions_in_classes.add(item)
                        methods.append({
                            'name': item.name,
                            'docstring': ast.get_docstring(item),
                            'args': [arg.arg for arg in item.args.args],
                            'is_async': isinstance(item, ast.AsyncFunctionDef)
                        })
                
                module_info['classes'].append({
                    'name': node.name,
                    'docstring': ast.get_docstring(node),
                    'methods': methods
                })
        
        # Second pass: collect module-level functions
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node not in functions_in_classes:
                module_info['functions'].append({
                    'name': node.name,
                    'docstring': ast.get_docstring(node),
                    'args': [arg.arg for arg in node.args.args],
                    'is_async': False
                })
            elif isinstance(node, ast.AsyncFunctionDef) and node not in functions_in_classes:
                module_info['functions'].append({
                    'name': node.name,
                    'docstring': ast.get_docstring(node),
                    'args': [arg.arg for arg in node.args.args],
                    'is_async': True
                })
        
        return module_info
    except Exception as e:
        return {
            'error': str(e),
            'module_docstring': None,
            'classes': [],
            'functions': []
        }

def format_signature(args, is_async=False):
    """Format function signature."""
    sig = ', '.join(args) if args else ''
    prefix = 'async def ' if is_async else 'def '
    return f"{prefix}({sig})"

def generate_html_documentation():
    """Generate combined HTML documentation for all pipeline modules."""
    
    modules = [
        'data_preprocessing_pipeline',
        'data_integration_pipeline',
        'data_analytics_pipeline',
        'main_data_pipeline',
        'vehicle_scheduling_pipeline',
        'data_pipeline_utils'
    ]
    
    output_file = 'PIPELINES_PYDOC_COMBINED_DOCUMENTATION.html'
    
    # HTML header
    html_header = f"""<!DOCTYPE html>
<html>
<head>
    <title>Transport Stack Pipelines - Pydoc Documentation</title>
    <meta charset="utf-8">
    <style>
        body {{
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            margin: 0;
            padding: 20px;
            background-color: #f5f5f5;
            line-height: 1.6;
        }}
        .header {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 30px;
            border-radius: 10px;
            margin-bottom: 30px;
            box-shadow: 0 4px 6px rgba(0,0,0,0.1);
        }}
        .header h1 {{
            margin: 0 0 10px 0;
            font-size: 2.5em;
        }}
        .header p {{
            margin: 5px 0;
            opacity: 0.9;
        }}
        .toc {{
            background-color: white;
            padding: 20px;
            border-radius: 10px;
            margin-bottom: 30px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        .toc h2 {{
            color: #667eea;
            margin-top: 0;
        }}
        .toc ul {{
            list-style-type: none;
            padding-left: 0;
            column-count: 2;
            column-gap: 20px;
        }}
        .toc li {{
            margin: 8px 0;
            break-inside: avoid;
        }}
        .toc a {{
            color: #667eea;
            text-decoration: none;
            font-weight: 500;
            padding: 5px 10px;
            display: block;
            border-radius: 5px;
            transition: background-color 0.3s;
        }}
        .toc a:hover {{
            background-color: #f0f0f0;
            text-decoration: none;
        }}
        .module-section {{
            background-color: white;
            padding: 30px;
            margin-bottom: 30px;
            border-radius: 10px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        .module-title {{
            color: #667eea;
            font-size: 2em;
            border-bottom: 3px solid #667eea;
            padding-bottom: 15px;
            margin-bottom: 25px;
        }}
        .class-section {{
            margin: 30px 0;
            padding: 20px;
            background-color: #f9f9f9;
            border-left: 4px solid #667eea;
            border-radius: 5px;
        }}
        .class-name {{
            color: #e74c3c;
            font-size: 1.5em;
            font-weight: bold;
            margin-bottom: 10px;
        }}
        .function-section {{
            margin: 20px 0;
            padding: 15px;
            background-color: #fafafa;
            border-left: 3px solid #27ae60;
            border-radius: 5px;
        }}
        .function-name {{
            color: #27ae60;
            font-size: 1.2em;
            font-weight: bold;
            margin-bottom: 10px;
        }}
        .signature {{
            font-family: 'Courier New', monospace;
            background-color: #2c3e50;
            color: #ecf0f1;
            padding: 10px;
            border-radius: 5px;
            margin: 10px 0;
            overflow-x: auto;
        }}
        .docstring {{
            background-color: #f8f9fa;
            padding: 15px;
            border-radius: 5px;
            margin: 10px 0;
            white-space: pre-wrap;
            border: 1px solid #dee2e6;
        }}
        .method-list {{
            margin-left: 20px;
            margin-top: 15px;
        }}
        .method-item {{
            margin: 10px 0;
            padding: 10px;
            background-color: white;
            border-radius: 5px;
            border-left: 2px solid #3498db;
        }}
        .error {{
            color: #e74c3c;
            background-color: #ffeaea;
            padding: 15px;
            border-radius: 5px;
            border-left: 4px solid #e74c3c;
        }}
        pre {{
            background-color: #f8f9fa;
            padding: 15px;
            border-radius: 5px;
            overflow-x: auto;
            border: 1px solid #dee2e6;
        }}
        code {{
            font-family: 'Courier New', monospace;
            font-size: 0.9em;
        }}
        .timestamp {{
            font-size: 0.9em;
            opacity: 0.8;
        }}
    </style>
</head>
<body>
    <div class="header">
        <h1>Transport Stack Pipelines</h1>
        <p><strong>Pydoc Documentation</strong> - Automatically Generated API Reference</p>
        <p class="timestamp">Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
    </div>
"""
    
    html_parts = [html_header]
    
    # Generate TOC
    toc_html = '<div class="toc"><h2>Table of Contents</h2><ul>'
    for module in modules:
        toc_html += f'<li><a href="#module-{module}">{module}</a></li>'
    toc_html += '</ul></div>'
    html_parts.append(toc_html)
    
    # Process each module
    script_dir = Path(__file__).parent
    pipelines_dir = script_dir.parent / 'pipelines'
    
    for module_name in modules:
        file_path = pipelines_dir / f"{module_name}.py"
        
        if not file_path.exists():
            html_parts.append(f"""
            <div class="module-section" id="module-{module_name}">
                <h2 class="module-title">{module_name}</h2>
                <div class="error">Error: Module file not found: {file_path}</div>
            </div>
            """)
            continue
        
        print(f"Processing {module_name}...")
        
        module_info = parse_python_file(file_path)
        
        module_html = f"""
        <div class="module-section" id="module-{module_name}">
            <h2 class="module-title">{module_name}</h2>
        """
        
        if 'error' in module_info:
            module_html += f'<div class="error">Error parsing module: {module_info["error"]}</div>'
        else:
            # Module docstring
            if module_info['module_docstring']:
                module_html += f"""
                <div class="docstring">
                    <strong>Module Description:</strong><br>
                    {module_info['module_docstring']}
                </div>
                """
            
            # Classes
            if module_info['classes']:
                for cls in module_info['classes']:
                    module_html += f"""
                    <div class="class-section">
                        <div class="class-name">class {cls['name']}</div>
                    """
                    
                    if cls['docstring']:
                        module_html += f"""
                        <div class="docstring">{cls['docstring']}</div>
                        """
                    
                    # Methods
                    if cls['methods']:
                        module_html += '<div class="method-list"><strong>Methods:</strong>'
                        for method in cls['methods']:
                            sig = format_signature(method['args'], method.get('is_async', False))
                            module_html += f"""
                            <div class="method-item">
                                <div class="function-name">{method['name']}</div>
                                <div class="signature">{sig}</div>
                                {f'<div class="docstring">{method["docstring"]}</div>' if method['docstring'] else ''}
                            </div>
                            """
                        module_html += '</div>'
                    
                    module_html += '</div>'
            
            # Functions
            if module_info['functions']:
                for func in module_info['functions']:
                    sig = format_signature(func['args'], func.get('is_async', False))
                    module_html += f"""
                    <div class="function-section">
                        <div class="function-name">def {func['name']}</div>
                        <div class="signature">{sig}</div>
                        {f'<div class="docstring">{func["docstring"]}</div>' if func['docstring'] else ''}
                    </div>
                    """
        
        module_html += '</div>'
        html_parts.append(module_html)
        print(f"Processed {module_name}")
    
    # Footer
    html_footer = """
    <div style="text-align: center; padding: 20px; color: #666; margin-top: 50px;">
        <p>Generated using Python AST parsing and pydoc-style formatting</p>
        <p>Transport Stack Data Processing Pipelines</p>
    </div>
</body>
</html>
"""
    html_parts.append(html_footer)
    
    # Write file
    combined_html = '\n'.join(html_parts)
    
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(combined_html)
    
    print(f"\nDocumentation written to: {output_file}")
    return output_file

if __name__ == '__main__':
    try:
        output_file = generate_html_documentation()
        print(f"\nSuccess! Documentation generated: {output_file}")
        print(f"   Open {output_file} in a web browser to view the documentation.")
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
