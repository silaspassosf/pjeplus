import * as vscode from 'vscode';
import * as path from 'path';
import { execFile } from 'child_process';
import { ErrorInfo } from './terminalErrorDetector';

interface CompilationCommand {
    executable: string;
    args: string[];
    kind: 'python' | 'node' | 'tsc' | 'ahk';
    staticMessage?: string;
}

export interface CompilationResult {
    success: boolean;
    output: string;
    errors: ErrorInfo[];
    executionTime: number;
}

export class AutoCompiler {
    
    public async compileAndValidateFile(editor: vscode.TextEditor): Promise<CompilationResult> {
        const filePath = editor.document.fileName;
        const startTime = Date.now();
        
        try {
            const fileExtension = filePath.split('.').pop()?.toLowerCase();
            let compilationCommands = this.getCompilationCommands(filePath, fileExtension);
            
            if (compilationCommands.length === 0) {
                return {
                    success: false,
                    output: 'Tipo de arquivo não suportado para compilação automática',
                    errors: [],
                    executionTime: Date.now() - startTime
                };
            }
            
            const results = await this.executeCommands(compilationCommands);
            const combinedOutput = results.map(r => r.output).join('\n');
            const allErrors = results.flatMap(r => r.errors);
            const success = results.every(r => r.success);
            
            return {
                success: success,
                output: combinedOutput,
                errors: allErrors,
                executionTime: Date.now() - startTime
            };
            
        } catch (error) {
            return {
                success: false,
                output: `Erro na compilação: ${error}`,
                errors: [],
                executionTime: Date.now() - startTime
            };
        }
    }
    
    private getCompilationCommands(filePath: string, fileExtension?: string): CompilationCommand[] {
        const commands: CompilationCommand[] = [];
        
        switch (fileExtension) {
            case 'py':
                // Python: syntax check primeiro, depois validação via sys.argv (sem interpolação)
                commands.push({
                    executable: 'python',
                    args: ['-m', 'py_compile', filePath],
                    kind: 'python'
                });
                commands.push({
                    executable: 'python',
                    args: [
                        '-c',
                        'import ast, sys; ast.parse(open(sys.argv[1], encoding="utf-8").read())',
                        filePath
                    ],
                    kind: 'python'
                });
                break;
                
            case 'js':
                // JavaScript: Node.js syntax check
                commands.push({
                    executable: 'node',
                    args: ['--check', filePath],
                    kind: 'node'
                });
                break;
                
            case 'ts':
                // TypeScript: tsc compilation via node sem shell
                commands.push({
                    executable: 'node',
                    args: [
                        '-e',
                        "const tsc = require.resolve('typescript/bin/tsc'); process.argv = [process.execPath, tsc, '--noEmit', process.argv[1]]; require(tsc);",
                        filePath
                    ],
                    kind: 'tsc'
                });
                break;
                
            case 'ahk':
                // AutoHotkey: validação manual sem invocar shell
                commands.push({
                    executable: '',
                    args: [],
                    kind: 'ahk',
                    staticMessage: `AutoHotkey file: ${filePath} - validação manual necessária`
                });
                break;
        }
        
        return commands;
    }
    
    private async executeCommands(commands: CompilationCommand[]): Promise<Array<{success: boolean, output: string, errors: ErrorInfo[]}>> {
        const results = [];
        
        for (const command of commands) {
            const result = await this.executeCommand(command);
            results.push(result);
            
            // Se falhou, não executa os próximos comandos
            if (!result.success) {
                break;
            }
        }
        
        return results;
    }
    
    private async executeCommand(command: CompilationCommand): Promise<{success: boolean, output: string, errors: ErrorInfo[]}> {
        if (command.staticMessage !== undefined) {
            return {
                success: true,
                output: command.staticMessage,
                errors: []
            };
        }

        return new Promise((resolve) => {
            execFile(
                command.executable,
                command.args,
                { shell: false, timeout: 8000, windowsHide: true },
                (error, stdout, stderr) => {
                    const output = [stdout, stderr].filter(Boolean).join('\n').trim();
                    const errors = this.parseCommandOutput(output, command.kind);
                    const success = !error && errors.length === 0;

                    resolve({
                        success,
                        output: output || (error ? error.message : 'Comando executado com sucesso'),
                        errors
                    });
                }
            );
        });
    }
    
    private parseCommandOutput(output: string, kind: CompilationCommand['kind']): ErrorInfo[] {
        const errors: ErrorInfo[] = [];
        const lines = output.split('\n');
        
        for (let i = 0; i < lines.length; i++) {
            const line = lines[i];
            
            // Python errors
            if (kind === 'python') {
                const pythonError = this.parsePythonError(line, lines, i);
                if (pythonError) {
                    errors.push(pythonError);
                }
            }
            
            // JavaScript/Node errors
            if (kind === 'node') {
                const jsError = this.parseJavaScriptError(line);
                if (jsError) {
                    errors.push(jsError);
                }
            }
            
            // TypeScript errors
            if (kind === 'tsc') {
                const tsError = this.parseTypeScriptError(line);
                if (tsError) {
                    errors.push(tsError);
                }
            }
        }
        
        return errors;
    }
    
    private parsePythonError(line: string, allLines: string[], index: number): ErrorInfo | null {
        const patterns = [
            /File "([^"]+)", line (\d+)/,
            /SyntaxError: (.+)/,
            /IndentationError: (.+)/,
            /(\w+Error): (.+)/
        ];
        
        for (const pattern of patterns) {
            const match = line.match(pattern);
            if (match) {
                if (match[1] && match[2]) {
                    return {
                        file: match[1],
                        line: parseInt(match[2]),
                        message: allLines[index + 1] || line,
                        type: 'python',
                        severity: 'error'
                    };
                } else if (match[1]) {
                    const prevLine = index > 0 ? allLines[index - 1] : '';
                    const fileMatch = prevLine.match(/File "([^"]+)", line (\d+)/);
                    
                    if (fileMatch) {
                        return {
                            file: fileMatch[1],
                            line: parseInt(fileMatch[2]),
                            message: match[0],
                            type: 'python',
                            severity: 'error'
                        };
                    }
                }
            }
        }
        
        return null;
    }
    
    private parseJavaScriptError(line: string): ErrorInfo | null {
        const patterns = [
            /^(.+):(\d+)$/,
            /at (.+):(\d+):(\d+)/,
            /SyntaxError: (.+)/
        ];
        
        for (const pattern of patterns) {
            const match = line.match(pattern);
            if (match) {
                if (match[1] && match[2]) {
                    return {
                        file: match[1],
                        line: parseInt(match[2]),
                        column: match[3] ? parseInt(match[3]) : undefined,
                        message: line,
                        type: 'javascript',
                        severity: 'error'
                    };
                }
            }
        }
        
        return null;
    }
    
    private parseTypeScriptError(line: string): ErrorInfo | null {
        // TypeScript error format: filename(line,col): error message
        const pattern = /^(.+)\((\d+),(\d+)\): (.+)$/;
        const match = line.match(pattern);
        
        if (match) {
            return {
                file: match[1],
                line: parseInt(match[2]),
                column: parseInt(match[3]),
                message: match[4],
                type: 'typescript',
                severity: 'error'
            };
        }
        
        return null;
    }
    
    public async showCompilationResult(result: CompilationResult, fileName: string): Promise<void> {
        if (result.success) {
            vscode.window.showInformationMessage(
                `✅ Compilação bem-sucedida: ${fileName} (${result.executionTime}ms)`
            );
        } else {
            const action = await vscode.window.showErrorMessage(
                `❌ Erro na compilação: ${fileName}`,
                'Ver Detalhes',
                'Auto-Fix com @restricted',
                'Ignorar'
            );
            
            if (action === 'Ver Detalhes') {
                const outputChannel = vscode.window.createOutputChannel('Restricted Copilot - Compilation');
                outputChannel.clear();
                outputChannel.appendLine(`=== COMPILAÇÃO: ${fileName} ===`);
                outputChannel.appendLine(`Tempo: ${result.executionTime}ms`);
                outputChannel.appendLine(`Status: ${result.success ? 'Sucesso' : 'Falha'}`);
                outputChannel.appendLine('');
                outputChannel.appendLine('=== OUTPUT ===');
                outputChannel.appendLine(result.output);
                
                if (result.errors.length > 0) {
                    outputChannel.appendLine('');
                    outputChannel.appendLine('=== ERROS ENCONTRADOS ===');
                    result.errors.forEach((error, index) => {
                        outputChannel.appendLine(`${index + 1}. ${error.file}:${error.line} - ${error.message}`);
                    });
                }
                
                outputChannel.show();
            } else if (action === 'Auto-Fix com @restricted') {
                if (result.errors.length > 0) {
                    await this.focusOnFirstError(result.errors[0]);
                }
            }
        }
    }
    
    private isPathWithinWorkspace(candidatePath: string): boolean {
        const trimmed = candidatePath.trim();
        if (!trimmed || trimmed.startsWith('\\\\') || trimmed.startsWith('//')) {
            return false;
        }
        const folders = vscode.workspace.workspaceFolders;
        if (!folders || folders.length === 0) {
            return false;
        }
        const resolvedTarget = path.resolve(trimmed);
        const isWin = process.platform === 'win32';
        const normalizedTarget = isWin ? resolvedTarget.toLowerCase() : resolvedTarget;

        return folders.some(folder => {
            const resolvedFolder = path.resolve(folder.uri.fsPath);
            const normalizedFolder = isWin ? resolvedFolder.toLowerCase() : resolvedFolder;
            const folderPrefix = normalizedFolder.endsWith(path.sep)
                ? normalizedFolder
                : normalizedFolder + path.sep;
            return normalizedTarget === normalizedFolder || normalizedTarget.startsWith(folderPrefix);
        });
    }

    private async focusOnFirstError(error: ErrorInfo): Promise<void> {
        try {
            const workspaceFolder = vscode.workspace.workspaceFolders?.[0];
            if (!workspaceFolder) return;

            const rawFile = (error.file || '').trim();
            if (!rawFile || rawFile.startsWith('\\\\') || rawFile.startsWith('//')) {
                return;
            }

            let targetFile: vscode.Uri | undefined;

            // Try to find the file within the workspace
            if (rawFile.includes('/') || rawFile.includes('\\')) {
                const resolved = path.isAbsolute(rawFile)
                    ? path.resolve(rawFile)
                    : path.resolve(workspaceFolder.uri.fsPath, rawFile);
                if (this.isPathWithinWorkspace(resolved)) {
                    targetFile = vscode.Uri.file(resolved);
                }
            } else {
                const files = await vscode.workspace.findFiles(`**/${rawFile}`);
                if (files[0] && this.isPathWithinWorkspace(files[0].fsPath)) {
                    targetFile = files[0];
                }
            }

            if (targetFile && this.isPathWithinWorkspace(targetFile.fsPath)) {
                const document = await vscode.workspace.openTextDocument(targetFile);
                const editor = await vscode.window.showTextDocument(document);

                const position = new vscode.Position(Math.max(0, error.line - 1), error.column || 0);
                editor.selection = new vscode.Selection(position, position);
                editor.revealRange(new vscode.Range(position, position));

                vscode.window.showInformationMessage(
                    `🎯 Focado no erro: ${error.message}. Use @restricted no chat para correção.`
                );
            }

        } catch (error) {
            console.log('Error focusing on compilation error:', error);
        }
    }
}
