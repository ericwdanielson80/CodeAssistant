#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Tue Dec 30 16:16:05 2025
@author: eric-danielson
"""

from PyQt6.Qsci import QsciScintilla, QsciLexerPython
from PyQt6.QtGui import QColor, QFont, QAction
from PyQt6.QtCore import pyqtSignal  # <--- NEW IMPORT

class CodeEditor(QsciScintilla):
    # Signal: Emits the line number (int) where the user clicked
    request_docstring = pyqtSignal(int)

    def __init__(self):
        super().__init__()

        # --- 1. Basic Setup ---
        self.setUtf8(True)
        self.setFont(QFont("Consolas", 12))

        # --- 2. Lexer ---
        self.lexer = QsciLexerPython()
        self.lexer.setDefaultFont(QFont("Consolas", 12))
        self.setLexer(self.lexer)

        # --- 3. Line Numbers ---
        self.setMarginType(0, QsciScintilla.MarginType.NumberMargin)
        self.setMarginWidth(0, "0000") 
        self.setMarginsForegroundColor(QColor("#a0a0a0"))

        # --- 4. Code Folding ---
        self.setFolding(QsciScintilla.FoldStyle.BoxedTreeFoldStyle)
        self.setMarginWidth(2, 14) 
        
        # --- 5. Indentation ---
        self.setIndentationsUseTabs(False)
        self.setTabWidth(4)
        self.setIndentationGuides(True)
        self.setAutoIndent(True)

        # --- 6. Caret & Selection ---
        self.setCaretLineVisible(True)
        self.setCaretLineBackgroundColor(QColor("#e8f2ff"))
        self.setCaretForegroundColor(QColor("black"))
        
        # --- 7. Autocomplete ---
        self.setAutoCompletionSource(QsciScintilla.AutoCompletionSource.AcsAll)
        self.setAutoCompletionThreshold(2)
        self.setAutoCompletionCaseSensitivity(False)

    def contextMenuEvent(self, event):
        """Overrides the standard right-click menu to add our AI tools."""
        # 1. Create the standard Scintilla menu
        menu = self.createStandardContextMenu()
        
        # 2. Add a separator and our custom action
        menu.addSeparator()
        action_docs = QAction("✨ Generate Docstring", self)
        action_docs.triggered.connect(self._trigger_docstring)
        menu.addAction(action_docs)
        
        # 3. Show the menu
        menu.exec(event.globalPos())

    def _trigger_docstring(self):
        """Internal handler to capture the cursor line and emit the signal."""
        line, _ = self.getCursorPosition()
        self.request_docstring.emit(line)

    def get_code(self):
        return self.text()

    def set_code(self, code_str):
        self.setText(code_str)
        
    def find_text(self, text, forward=True):
        """
        Searches for text. If found, scrolls to and highlights the line.
        """
        if not text:
            return False

        line, col = self.getCursorPosition()
        
        # findFirst parameters: 
        # expr, re, cs, wo, wrap, forward, line, index, show, posix
        found = self.findFirst(
            text, 
            False, # re: Regular Expression
            False, # cs: Case Sensitive
            False, # wo: Whole Word
            True,  # wrap: Wrap around document
            forward, 
            line if forward else line, 
            col if forward else col,
            True   # show: Make visible/selected
        )
        
        if not found:
            # Optional: provide visual feedback if not found
            self.setCaretLineBackgroundColor(QColor("#ffcccc")) # Brief red flash
        else:
            self.setCaretLineBackgroundColor(QColor("#e8f2ff")) # Reset to default
            
        return found