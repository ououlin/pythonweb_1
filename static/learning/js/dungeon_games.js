(function() {
    'use strict';

    /* ========== AUDIO ENGINE · Web Audio API 音效 ========== */
    const AudioFX = {
        ctx: null,
        muted: false,

        init: function() {
            try {
                this.ctx = new (window.AudioContext || window.webkitAudioContext)();
            } catch(e) {
                this.ctx = null;
            }
            this.muted = window.LIOU_AUDIO_MUTED || false;
        },

        isMuted: function() {
            return this.muted || window.LIOU_AUDIO_MUTED || false;
        },

        play: function(freq, type, duration, vol, ramp) {
            if (this.isMuted() || !this.ctx) return;
            if (this.ctx.state === 'suspended') this.ctx.resume();
            var osc = this.ctx.createOscillator();
            var gain = this.ctx.createGain();
            osc.type = type || 'square';
            osc.frequency.value = freq || 440;
            gain.gain.setValueAtTime((vol || 0.12), this.ctx.currentTime);
            if (ramp) gain.gain.exponentialRampToValueAtTime(0.001, this.ctx.currentTime + (duration || 0.15));
            osc.connect(gain);
            gain.connect(this.ctx.destination);
            osc.start();
            osc.stop(this.ctx.currentTime + (duration || 0.15));
        },

        sfx: {
            correct: function(a) { a.play(880, 'square', 0.1, 0.10); },
            wrong: function(a) { a.play(200, 'sawtooth', 0.18, 0.08); },
            combo: function(a) { a.play(1200, 'square', 0.08, 0.10); setTimeout(function() { a.play(1600, 'square', 0.08, 0.10); }, 60); },
            victory: function(a) {
                a.play(523, 'square', 0.12, 0.12);
                setTimeout(function() { a.play(659, 'square', 0.12, 0.12); }, 100);
                setTimeout(function() { a.play(784, 'square', 0.12, 0.12); }, 200);
                setTimeout(function() { a.play(1047, 'square', 0.2, 0.15); }, 300);
            },
            defeat: function(a) {
                a.play(400, 'sawtooth', 0.2, 0.08);
                setTimeout(function() { a.play(300, 'sawtooth', 0.2, 0.08); }, 150);
                setTimeout(function() { a.play(200, 'sawtooth', 0.35, 0.08); }, 300);
            },
            click: function(a) { a.play(600, 'sine', 0.04, 0.06); },
            dodge: function(a) { a.play(500, 'sine', 0.06, 0.06); },
            hit: function(a) { a.play(100, 'sawtooth', 0.25, 0.10); },
            badge: function(a) {
                a.play(660, 'triangle', 0.1, 0.10);
                setTimeout(function() { a.play(880, 'triangle', 0.1, 0.10); }, 80);
                setTimeout(function() { a.play(1100, 'triangle', 0.15, 0.12); }, 160);
            }
        }
    };
    AudioFX.init();

    const GameEngine = {
        currentGame: null,
        container: null,
        stageData: null,
        dungeonId: null,
        stageId: null,
        score: 0,
        correctCount: 0,
        totalCount: 0,
        timeSpent: 0,
        timerInterval: null,
        gameActive: false,
        csrfToken: '',

        init: function(config) {
            this.dungeonId = config.dungeonId;
            this.stageId = config.stageId;
            this.csrfToken = config.csrfToken;
            this.container = document.getElementById('game-container');
            this.stageData = config.stageData;
            this.gameConfig = config.gameConfig || {};
            this.loadGame(this.stageData.task_type);
        },

        loadGame: function(gameType) {
            this.cleanup();
            this.score = 0;
            this.correctCount = 0;
            this.totalCount = 0;
            this.timeSpent = 0;
            this.gameActive = true;

            switch (gameType) {
                case 'quiz': this.initQuiz(); break;
                case 'typing_race': this.initTypingRace(); break;
                case 'memory_match': this.initMemoryMatch(); break;
                case 'code_sort': this.initCodeSort(); break;
                case 'math_speed': this.initMathSpeed(); break;
                case 'click_reaction': this.initClickReaction(); break;
                case 'dodge_game': this.initDodgeGame(); break;
                default: this.initQuiz();
            }
        },

        cleanup: function() {
            if (this.timerInterval) {
                clearInterval(this.timerInterval);
                this.timerInterval = null;
            }
            this.gameActive = false;
            if (this.container) {
                this.container.innerHTML = '';
            }
        },

        startTimer: function(seconds, onTick, onEnd) {
            var remaining = seconds;
            var self = this;
            var startTime = Date.now();
            if (onTick) onTick(remaining);

            this.timerInterval = setInterval(function() {
                remaining--;
                self.timeSpent = Math.floor((Date.now() - startTime) / 1000);
                if (onTick) onTick(remaining);
                if (remaining <= 0) {
                    clearInterval(self.timerInterval);
                    self.timerInterval = null;
                    self.timeSpent = seconds;
                    if (onEnd) onEnd();
                }
            }, 1000);
        },

        submitResult: function() {
            var self = this;
            var data = {
                score: this.score,
                time_spent: this.timeSpent,
                correct_count: this.correctCount,
                total_count: this.totalCount
            };

            fetch('/dungeons/' + this.dungeonId + '/stage/' + this.stageId + '/submit/', {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': this.csrfToken
                },
                body: JSON.stringify(data)
            })
            .then(function(resp) { return resp.json(); })
            .then(function(result) { self.handleBattleResult(result); })
            .catch(function() {
                self.showInlineMessage('网络错误，请稍后重试', 'error');
            });
        },

        handleBattleResult: function(result) {
            // 1) 视觉特效（伤害浮字、状态条、日志、随机事件）
            this.applyBattleEffects(result);

            // 2) 终止 / 推进
            if (result.is_completed) {
                this.showVictoryOverlay(result);
                return;
            }
            if (result.defeated) {
                this.showDefeatOverlay(result);
                return;
            }
            if (result.advanced && result.next_stage) {
                var self = this;
                // 短暂展示战斗反馈，再无刷新进入下一关
                this.flashStageTransition(result, function() {
                    self.transitionToStage(result.next_stage);
                });
            } else {
                // 未推进（理论上不会到这里），软提示
                this.showInlineMessage(result.message || '请继续挑战', 'info');
            }
        },

        applyBattleEffects: function(result) {
            this.updateStatsDisplay(result);
            this.appendBattleLogs(result.fresh_logs || []);

            var monsterAvatar = document.querySelector('.fighter.monster .hud-avatar');
            var playerAvatar = document.querySelector('.fighter.player .hud-avatar');

            if (result.damage_dealt > 0) {
                this.floatText(monsterAvatar, '-' + result.damage_dealt + ' XP', 'damage-dealt');
                if (monsterAvatar) {
                    monsterAvatar.classList.add('hit-flash');
                    setTimeout(function() { monsterAvatar.classList.remove('hit-flash'); }, 350);
                }
                this.shakeMonsterHp();
            }
            if (result.damage_taken > 0) {
                this.floatText(playerAvatar, '-' + result.damage_taken + ' HP', 'damage-taken');
                if (playerAvatar) {
                    playerAvatar.classList.add('hit-flash');
                    setTimeout(function() { playerAvatar.classList.remove('hit-flash'); }, 350);
                }
            }
            if (result.shield_absorbed > 0) {
                var shieldRow = document.getElementById('player-shield');
                this.floatText(shieldRow || playerAvatar, '🛡️ -' + result.shield_absorbed, 'shield');
            }
            if (result.is_weakness) {
                this.showInlineMessage('🔥 弱点攻击！伤害 ×' + result.multiplier, 'weakness');
            }
            if (result.skill_name) {
                this.showInlineMessage('✨ ' + result.skill_name, 'skill');
            }
            if (result.random_event && result.random_event.type !== 'nothing') {
                this.showToast(result.random_event.message, result.random_event.type);
            }
            if (result.badges && result.badges.length > 0) {
                AudioFX.sfx.badge(AudioFX);
                for (var i = 0; i < result.badges.length; i++) {
                    var b = result.badges[i];
                    this.showToast('🏅 解锁徽章 ' + (b.icon || '') + ' ' + b.name, 'badge');
                }
            }
        },

        flashStageTransition: function(result, after) {
            var self = this;
            var overlay = document.createElement('div');
            overlay.className = 'game-result-overlay victory stage-flash';
            overlay.innerHTML =
                '<div class="game-result-card">' +
                    '<div class="result-icon">⚔️</div>' +
                    '<h2>击败 ' + (this.stageData.monster_name || '怪物') + '！</h2>' +
                    '<p>+' + (result.damage_dealt || 0) + ' XP · 连击 ×' + (result.combo_count || 0) + '</p>' +
                    '<p class="next-hint">即将进入下一关...</p>' +
                '</div>';
            this.container.appendChild(overlay);
            setTimeout(function() {
                if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
                if (after) after();
            }, 1200);
        },

        transitionToStage: function(stagePayload) {
            // 更新 self 状态
            this.stageId = stagePayload.id;
            this.stageData = {
                task_type: stagePayload.task_type,
                description: stagePayload.description,
                target_answer: stagePayload.target_answer,
                hint: stagePayload.hint,
                monster_name: stagePayload.monster_name
            };
            this.gameConfig = stagePayload.game_config || {};

            // 更新页面右侧"当前敌人"面板
            this.updateMonsterPanel(stagePayload);

            // 加载下一个小游戏
            this.loadGame(stagePayload.task_type);
        },

        updateMonsterPanel: function(stage) {
            // 新 HUD 头像区
            var iconEl = document.getElementById('monster-icon-el');
            if (iconEl) iconEl.textContent = stage.monster_icon || '👾';
            var nameEl = document.getElementById('monster-name-el');
            if (nameEl) nameEl.textContent = stage.monster_name || '未知怪物';
            var typeTag = document.getElementById('monster-type-tag');
            if (typeTag) typeTag.textContent = stage.game_type_label || '答题';
            var bossTag = document.getElementById('monster-boss-tag');
            if (bossTag) bossTag.style.display = stage.is_boss ? '' : 'none';

            // 怪物头像渐变颜色
            var monsterAvatar = document.querySelector('.fighter.monster .hud-avatar');
            if (monsterAvatar && stage.monster_color) {
                var c = stage.monster_color;
                monsterAvatar.style.background =
                    'linear-gradient(135deg, ' + this.hexAlpha(c, 0.55) + ', ' + this.hexAlpha(c, 0.85) + ')';
                monsterAvatar.style.borderColor = this.hexAlpha(c, 0.55);
                monsterAvatar.style.boxShadow = '0 0 0 3px ' + this.hexAlpha(c, 0.25) + ', inset 0 0 16px rgba(255,255,255,0.10)';
            }

            // 怪物 HP 条 + 文字（每次进新关都重置满血）
            var hpFill = document.getElementById('monster-hp-fill');
            if (hpFill) {
                hpFill.style.width = '0%';
                requestAnimationFrame(function() { hpFill.style.width = '100%'; });
            }
            var hpText = document.getElementById('monster-hp-text');
            if (hpText) hpText.textContent = stage.monster_hp;
            var atkText = document.getElementById('monster-atk-text');
            if (atkText) atkText.textContent = stage.monster_attack;
            var hintEl = document.getElementById('monster-hint-el');
            if (hintEl) hintEl.textContent = '💡 ' + (stage.hint || '未知弱点');

            // 挑战面板：类型 tag / 关卡描述 / 特殊技能
            var panelTag = document.getElementById('panel-type-tag');
            if (panelTag) panelTag.textContent = stage.game_type_label || '答题';

            var brief = document.getElementById('stage-brief');
            if (brief) {
                if (stage.description) {
                    brief.textContent = stage.description;
                    brief.style.display = '';
                } else {
                    brief.style.display = 'none';
                }
            }

            var special = document.getElementById('stage-special');
            if (special) {
                if (stage.special_ability) {
                    special.textContent = '💫 ' + stage.special_ability;
                    special.style.display = '';
                } else {
                    special.style.display = 'none';
                }
            }

            // 旧版描述/特殊面板（如果还在）
            var panel = document.querySelector('.monster-panel');
            if (panel) {
                panel.style.borderLeftColor = stage.monster_color || '#ef4444';
                var pIcon = panel.querySelector('.monster-icon');
                var pName = panel.querySelector('.monster-header strong');
                var pBossTag = panel.querySelector('.boss-tag');
                var pTypeTag = panel.querySelector('.game-type-tag');
                var pStats = panel.querySelectorAll('.monster-stats span');
                if (pIcon) pIcon.textContent = stage.monster_icon || '👾';
                if (pName) pName.textContent = stage.monster_name || '未知怪物';
                if (pTypeTag) pTypeTag.textContent = stage.game_type_label || '答题';
                if (pBossTag) pBossTag.style.display = stage.is_boss ? '' : 'none';
                if (pStats.length >= 2) {
                    pStats[0].textContent = 'HP ' + stage.monster_hp;
                    pStats[1].textContent = 'ATK ' + stage.monster_attack;
                }
                var pWeak = panel.parentElement && panel.parentElement.querySelector('.monster-weakness');
                if (pWeak) pWeak.textContent = '💡 弱点提示：' + (stage.hint || '无');
                var pSpecial = panel.parentElement && panel.parentElement.querySelector('.monster-special');
                if (pSpecial) {
                    if (stage.special_ability) {
                        pSpecial.textContent = '💫 特殊技能：' + stage.special_ability;
                        pSpecial.style.display = '';
                    } else {
                        pSpecial.style.display = 'none';
                    }
                }
            }
        },

        hexAlpha: function(hex, alpha) {
            // #ef4444 → rgba(239, 68, 68, alpha)
            if (!hex || hex[0] !== '#' || (hex.length !== 4 && hex.length !== 7)) {
                return 'rgba(239, 68, 68, ' + alpha + ')';
            }
            var h = hex.length === 4
                ? hex.slice(1).split('').map(function(c) { return c + c; }).join('')
                : hex.slice(1);
            var r = parseInt(h.slice(0, 2), 16);
            var g = parseInt(h.slice(2, 4), 16);
            var b = parseInt(h.slice(4, 6), 16);
            return 'rgba(' + r + ',' + g + ',' + b + ',' + alpha + ')';
        },

        shakeMonsterHp: function() {
            var fill = document.getElementById('monster-hp-fill');
            if (!fill) return;
            var current = parseFloat(fill.style.width) || 100;
            var next = Math.max(0, current - (20 + Math.random() * 30));
            fill.style.width = next + '%';
            var hpText = document.getElementById('monster-hp-text');
            if (hpText) {
                var startNum = parseInt(hpText.textContent, 10) || 100;
                var endNum = Math.max(0, Math.floor(startNum * next / Math.max(current, 0.01)));
                hpText.textContent = endNum;
            }
            var avatar = document.querySelector('.fighter.monster .hud-avatar');
            if (avatar) {
                avatar.classList.remove('hud-shake');
                void avatar.offsetWidth;
                avatar.classList.add('hud-shake');
            }
        },

        showVictoryOverlay: function(result) {
            AudioFX.sfx.victory(AudioFX);
            var badgesHtml = '';
            if (result.badges && result.badges.length) {
                badgesHtml = '<div class="result-badges">' +
                    result.badges.map(function(b) {
                        return '<span class="result-badge">' + b.icon + ' ' + b.name + '</span>';
                    }).join('') + '</div>';
            }
            var overlay = document.createElement('div');
            overlay.className = 'game-result-overlay victory';
            overlay.innerHTML =
                '<div class="game-result-card">' +
                    '<div class="result-icon">🏆</div>' +
                    '<h2>副本通关！</h2>' +
                    '<p>' + this.escapeHtml(result.message || '') + '</p>' +
                    '<div class="result-stats">' +
                        '<span>得分 ' + (result.score || 0) + '</span>' +
                        '<span>回合 ' + (result.turn_count || 0) + '</span>' +
                        '<span>连击 x' + (result.combo_count || 0) + '</span>' +
                    '</div>' +
                    badgesHtml +
                    '<button class="btn primary" onclick="location.reload()">查看战果</button>' +
                '</div>';
            this.container.innerHTML = '';
            this.container.appendChild(overlay);
        },

        showDefeatOverlay: function(result) {
            AudioFX.sfx.defeat(AudioFX);
            var overlay = document.createElement('div');
            overlay.className = 'game-result-overlay defeat';
            overlay.innerHTML =
                '<div class="game-result-card">' +
                    '<div class="result-icon">💀</div>' +
                    '<h2>挑战失败</h2>' +
                    '<p>' + this.escapeHtml(result.message || '') + '</p>' +
                    '<div class="result-stats">' +
                        '<span>HP ' + (result.hp || 0) + '/' + (result.max_hp || 100) + '</span>' +
                        '<span>得分 ' + (result.score || 0) + '</span>' +
                    '</div>' +
                    '<button class="btn primary" onclick="location.reload()">回到入口</button>' +
                '</div>';
            this.container.innerHTML = '';
            this.container.appendChild(overlay);
        },

        updateStatsDisplay: function(result) {
            var maxHp = result.max_hp || 100;

            // HP 条 + 文本
            this.setBar('player-hp-fill', result.hp, maxHp, true);
            this.setNum('player-hp-text', result.hp);

            // 能量条 + 文本
            this.setBar('player-energy-fill', result.skill_energy, 100, false);
            this.setNum('player-energy-text', result.skill_energy);

            // 护盾条（仅在有值时显示）
            var shieldRow = document.getElementById('player-shield');
            if (shieldRow) {
                if (result.shield > 0) {
                    shieldRow.style.display = '';
                    this.setBar('player-shield-fill', result.shield, maxHp, false);
                    this.setNum('player-shield-text', result.shield);
                } else {
                    shieldRow.style.display = 'none';
                }
            }

            // 连击徽章
            var comboEl = document.getElementById('player-combo');
            if (comboEl) {
                if (result.combo_count > 0) {
                    comboEl.style.display = '';
                    comboEl.textContent = '🔥 x' + result.combo_count;
                    this.pulse(comboEl);
                } else {
                    comboEl.style.display = 'none';
                }
            }

            // 阶段、得分
            var stageEl = document.getElementById('player-stage');
            if (stageEl) {
                stageEl.textContent = '第 ' + ((result.current_stage_index || 0) + 1) +
                    ' / ' + (result.total_stages || '?') + ' 关';
            }
            var scoreEl = document.getElementById('player-score');
            if (scoreEl) {
                scoreEl.textContent = '⭐ ' + (result.score || 0);
                this.pulse(scoreEl);
            }
            var turnEl = document.getElementById('player-turn');
            if (turnEl) turnEl.textContent = result.turn_count || 0;

            // VS 阶段进度点
            var dots = document.querySelectorAll('#vs-progress .vs-dot');
            var idx = result.current_stage_index || 0;
            dots.forEach(function(dot, i) {
                dot.classList.remove('done', 'active');
                if (i < idx) dot.classList.add('done');
                if (i === idx) dot.classList.add('active');
            });
        },

        setBar: function(id, current, max, warnLow) {
            var fill = document.getElementById(id);
            if (!fill || !max) return;
            var pct = Math.max(0, Math.min(100, (current / max) * 100));
            fill.style.width = pct + '%';
            if (warnLow) {
                fill.classList.toggle('low', pct > 0 && pct <= 25);
            }
        },

        setNum: function(id, val) {
            var el = document.getElementById(id);
            if (!el) return;
            var start = parseFloat(el.textContent) || 0;
            var end = parseFloat(val) || 0;
            if (start === end) return;
            var dur = 380;
            var t0 = performance.now();
            function tick(t) {
                var k = Math.min(1, (t - t0) / dur);
                var ease = 1 - Math.pow(1 - k, 3);
                el.textContent = Math.round(start + (end - start) * ease);
                if (k < 1) requestAnimationFrame(tick);
            }
            requestAnimationFrame(tick);
        },

        pulse: function(el) {
            if (!el) return;
            el.classList.remove('stat-pulse');
            // 触发重绘
            void el.offsetWidth;
            el.classList.add('stat-pulse');
        },

        floatText: function(anchorEl, text, kind) {
            if (!anchorEl) return;
            var rect = anchorEl.getBoundingClientRect();
            var node = document.createElement('div');
            node.className = 'float-text float-' + (kind || 'damage-dealt');
            node.textContent = text;
            node.style.left = (rect.left + rect.width / 2 + window.scrollX) + 'px';
            node.style.top = (rect.top + window.scrollY) + 'px';
            document.body.appendChild(node);
            setTimeout(function() {
                if (node.parentNode) node.parentNode.removeChild(node);
            }, 1100);
        },

        showInlineMessage: function(text, kind) {
            var node = document.createElement('div');
            node.className = 'game-inline-msg msg-' + (kind || 'info');
            node.textContent = text;
            this.container.appendChild(node);
            setTimeout(function() {
                if (node.parentNode) node.parentNode.removeChild(node);
            }, 1500);
        },

        showToast: function(text, kind) {
            var stack = document.getElementById('dungeon-toast-stack');
            if (!stack) {
                stack = document.createElement('div');
                stack.id = 'dungeon-toast-stack';
                stack.className = 'toast-stack';
                document.body.appendChild(stack);
            }
            var node = document.createElement('div');
            node.className = 'toast toast-' + (kind || 'info');
            node.textContent = text;
            stack.appendChild(node);
            setTimeout(function() { node.classList.add('toast-out'); }, 2400);
            setTimeout(function() {
                if (node.parentNode) node.parentNode.removeChild(node);
            }, 3000);
        },

        appendBattleLogs: function(logs) {
            if (!logs || !logs.length) return;
            var list = document.querySelector('.battle-log-list');
            if (!list) return;
            // 清空 "战斗尚未开始..." 提示
            var empty = list.querySelector('.empty-log');
            if (empty) empty.remove();

            for (var i = 0; i < logs.length; i++) {
                var log = logs[i];
                var item = document.createElement('div');
                item.className = 'battle-log-item battle-log-' + log.action_type + ' log-fresh';
                var icon = '📝';
                switch (log.action_type) {
                    case 'attack': icon = '⚔️'; break;
                    case 'skill': icon = '✨'; break;
                    case 'damage': icon = '💥'; break;
                    case 'heal': icon = '💚'; break;
                    case 'weakness': icon = '🔥'; break;
                    case 'victory': icon = '🎉'; break;
                    case 'defeat': icon = '☠️'; break;
                    case 'item': icon = '🎁'; break;
                }
                item.innerHTML =
                    '<span class="log-icon">' + icon + '</span>' +
                    '<span class="log-message">' + this.escapeHtml(log.message) + '</span>';
                list.insertBefore(item, list.firstChild);
            }
            // 限制日志条数，避免越堆越多
            var items = list.querySelectorAll('.battle-log-item');
            for (var j = 30; j < items.length; j++) {
                items[j].remove();
            }
        },

        renderGameHeader: function(title, timeLimit) {
            var html =
                '<div class="game-header">' +
                    '<div class="game-title">' + title + '</div>' +
                    '<div class="game-timer">⏱ <span id="game-timer-display">' + timeLimit + '</span>s</div>' +
                    '<div class="game-score">⭐ <span id="game-score-display">0</span></div>' +
                '</div>';
            return html;
        },

        updateScoreDisplay: function() {
            var el = document.getElementById('game-score-display');
            if (el) el.textContent = this.score;
        },

        /* ========== QUIZ GAME ========== */
        initQuiz: function() {
            var self = this;
            var config = this.gameConfig;
            var questions = config.questions || [{
                q: this.stageData.description || '请回答问题',
                options: [this.stageData.target_answer || '答案A', '错误答案B', '错误答案C', '错误答案D'],
                answer: 0
            }];
            var timeLimit = config.time_limit || 30;
            var currentQ = 0;
            var answered = 0;

            var html = this.renderGameHeader('📝 答题挑战', timeLimit);
            html += '<div class="game-body quiz-game">';
            html += '<div id="quiz-question" class="quiz-question"></div>';
            html += '<div id="quiz-options" class="quiz-options"></div>';
            html += '<div class="quiz-progress">第 <span id="quiz-current">1</span>/' + questions.length + ' 题</div>';
            html += '</div>';
            this.container.innerHTML = html;

            var showQuestion = function() {
                if (currentQ >= questions.length) {
                    self.gameActive = false;
                    clearInterval(self.timerInterval);
                    self.submitResult();
                    return;
                }
                var q = questions[currentQ];
                document.getElementById('quiz-question').textContent = q.q;
                document.getElementById('quiz-current').textContent = currentQ + 1;
                var optsHtml = '';
                for (var i = 0; i < q.options.length; i++) {
                    optsHtml += '<button class="quiz-option" data-idx="' + i + '">' +
                        '<span class="opt-letter">' + String.fromCharCode(65 + i) + '</span>' +
                        '<span class="opt-text">' + q.options[i] + '</span>' +
                    '</button>';
                }
                var optsEl = document.getElementById('quiz-options');
                optsEl.innerHTML = optsHtml;
                optsEl.querySelectorAll('.quiz-option').forEach(function(btn) {
                    btn.addEventListener('click', function() {
                        if (!self.gameActive) return;
                        var idx = parseInt(this.dataset.idx);
                        self.totalCount++;
                        answered++;
                        if (idx === q.answer) {
                            self.correctCount++;
                            self.score += 100 + Math.max(0, (timeLimit - self.timeSpent) * 3);
                            this.classList.add('correct');
                            AudioFX.sfx.correct(AudioFX);
                        } else {
                            this.classList.add('wrong');
                            AudioFX.sfx.wrong(AudioFX);
                            optsEl.querySelector('.quiz-option[data-idx="' + q.answer + '"]').classList.add('correct');
                        }
                        self.updateScoreDisplay();
                        optsEl.querySelectorAll('.quiz-option').forEach(function(b) { b.disabled = true; });
                        setTimeout(function() {
                            currentQ++;
                            showQuestion();
                        }, 800);
                    });
                });
            };

            showQuestion();
            this.startTimer(timeLimit,
                function(rem) { document.getElementById('game-timer-display').textContent = rem; },
                function() { self.gameActive = false; self.submitResult(); }
            );
        },

        /* ========== TYPING RACE ========== */
        initTypingRace: function() {
            var self = this;
            var config = this.gameConfig;
            var text = config.text || 'print("Hello, AI World!")\nfor i in range(10):\n    print(i)';
            var timeLimit = config.time_limit || 30;
            var lines = text.split('\n');
            var currentLine = 0;
            var started = false;

            var html = this.renderGameHeader('⌨️ 打字竞速', timeLimit);
            html += '<div class="game-body typing-game">';
            html += '<div class="typing-target" id="typing-target"></div>';
            html += '<textarea id="typing-input" class="typing-input" placeholder="在此输入代码..." disabled></textarea>';
            html += '<div class="typing-stats">';
            html += '<span>速度: <strong id="typing-wpm">0</strong> WPM</span>';
            html += '<span>进度: <strong id="typing-progress">0/' + lines.length + '</strong></span>';
            html += '</div>';
            html += '</div>';
            this.container.innerHTML = html;

            var targetEl = document.getElementById('typing-target');
            var inputEl = document.getElementById('typing-input');

            var renderTarget = function() {
                if (currentLine >= lines.length) {
                    self.gameActive = false;
                    clearInterval(self.timerInterval);
                    self.submitResult();
                    return;
                }
                var html2 = '';
                for (var i = 0; i < lines.length; i++) {
                    var cls = '';
                    if (i < currentLine) cls = 'done';
                    else if (i === currentLine) cls = 'current';
                    html2 += '<span class="typing-line ' + cls + '">' + self.escapeHtml(lines[i]) + '</span>';
                }
                targetEl.innerHTML = html2;
                document.getElementById('typing-progress').textContent = currentLine + '/' + lines.length;
            };

            renderTarget();
            inputEl.disabled = false;
            inputEl.focus();

            var startTime = null;
            var charCount = 0;

            inputEl.addEventListener('input', function() {
                if (!self.gameActive) return;
                if (!started) {
                    started = true;
                    startTime = Date.now();
                }
                var typed = inputEl.value;
                var target = lines[currentLine] || '';
                charCount += 1;

                if (typed === target) {
                    self.totalCount++;
                    self.correctCount++;
                    self.score += 150;
                    self.updateScoreDisplay();
                    AudioFX.sfx.correct(AudioFX);
                    currentLine++;
                    inputEl.value = '';
                    if (currentLine >= lines.length) {
                        self.gameActive = false;
                        clearInterval(self.timerInterval);
                        self.submitResult();
                    } else {
                        renderTarget();
                    }
                } else if (typed.length >= target.length && typed !== target) {
                    self.totalCount++;
                    inputEl.classList.add('error-shake');
                    setTimeout(function() { inputEl.classList.remove('error-shake'); }, 400);
                }

                var elapsed = (Date.now() - (startTime || Date.now())) / 60000;
                var wpm = elapsed > 0 ? Math.round((charCount / 5) / elapsed) : 0;
                document.getElementById('typing-wpm').textContent = wpm;
            });

            this.startTimer(timeLimit,
                function(rem) { document.getElementById('game-timer-display').textContent = rem; },
                function() { self.gameActive = false; self.submitResult(); }
            );
        },

        /* ========== MEMORY MATCH ========== */
        initMemoryMatch: function() {
            var self = this;
            var config = this.gameConfig;
            var pairs = config.pairs || [
                ['AI', '人工智能'],
                ['ML', '机器学习'],
                ['DL', '深度学习'],
                ['NN', '神经网络'],
                ['CV', '计算机视觉'],
                ['NLP', '自然语言处理']
            ];
            var timeLimit = config.time_limit || 60;
            var cards = [];
            var flipped = [];
            var matched = 0;
            var lockBoard = false;
            var attempts = 0;

            for (var i = 0; i < pairs.length; i++) {
                cards.push({ id: i, text: pairs[i][0], pairId: i, type: 'term' });
                cards.push({ id: i + pairs.length, text: pairs[i][1], pairId: i, type: 'def' });
            }
            cards = self.shuffleArray(cards);

            var html = this.renderGameHeader('🧠 记忆翻牌', timeLimit);
            html += '<div class="game-body memory-game">';
            html += '<div class="memory-grid" id="memory-grid">';
            for (var j = 0; j < cards.length; j++) {
                html += '<div class="memory-card" data-idx="' + j + '" data-pair="' + cards[j].pairId + '">' +
                    '<div class="memory-card-inner">' +
                        '<div class="memory-card-front">?</div>' +
                        '<div class="memory-card-back">' + cards[j].text + '</div>' +
                    '</div>' +
                '</div>';
            }
            html += '</div>';
            html += '<div class="memory-stats">已配对: <strong id="memory-matched">0</strong>/' + pairs.length + '</div>';
            html += '</div>';
            this.container.innerHTML = html;

            var grid = document.getElementById('memory-grid');
            grid.querySelectorAll('.memory-card').forEach(function(card) {
                card.addEventListener('click', function() {
                    if (!self.gameActive || lockBoard) return;
                    var idx = parseInt(this.dataset.idx);
                    if (flipped.includes(idx) || cards[idx].matched) return;

                    this.classList.add('flipped');
                    flipped.push(idx);

                    if (flipped.length === 2) {
                        attempts++;
                        self.totalCount++;
                        lockBoard = true;
                        var c1 = cards[flipped[0]];
                        var c2 = cards[flipped[1]];

                        if (c1.pairId === c2.pairId && c1.type !== c2.type) {
                            self.correctCount++;
                            self.score += 200;
                            self.updateScoreDisplay();
                            AudioFX.sfx.correct(AudioFX);
                            matched++;
                            document.getElementById('memory-matched').textContent = matched;
                            cards[flipped[0]].matched = true;
                            cards[flipped[1]].matched = true;
                            flipped = [];
                            lockBoard = false;

                            if (matched === pairs.length) {
                                self.gameActive = false;
                                clearInterval(self.timerInterval);
                                setTimeout(function() { self.submitResult(); }, 500);
                            }
                        } else {
                            setTimeout(function() {
                                grid.querySelectorAll('.memory-card[data-idx="' + flipped[0] + '"], .memory-card[data-idx="' + flipped[1] + '"]').forEach(function(c) {
                                    c.classList.remove('flipped');
                                });
                                flipped = [];
                                lockBoard = false;
                            }, 800);
                        }
                    }
                });
            });

            this.startTimer(timeLimit,
                function(rem) { document.getElementById('game-timer-display').textContent = rem; },
                function() { self.gameActive = false; self.submitResult(); }
            );
        },

        /* ========== CODE SORT ========== */
        initCodeSort: function() {
            var self = this;
            var config = this.gameConfig;
            var blocks = config.blocks || [
                'import numpy as np',
                'data = np.array([1,2,3])',
                'mean = np.mean(data)',
                'print(f"均值: {mean}")'
            ];
            var correctOrder = config.correct_order || [0, 1, 2, 3];
            var timeLimit = config.time_limit || 45;
            var shuffled = self.shuffleArray(blocks.map(function(b, i) { return { text: b, origIdx: i }; }));

            var html = this.renderGameHeader('🔢 代码排序', timeLimit);
            html += '<div class="game-body sort-game">';
            html += '<p class="sort-hint">拖拽或点击上下箭头，将代码块按正确顺序排列</p>';
            html += '<div class="sort-list" id="sort-list">';
            for (var i = 0; i < shuffled.length; i++) {
                html += '<div class="sort-item" draggable="true" data-orig="' + shuffled[i].origIdx + '">' +
                    '<span class="sort-num">' + (i + 1) + '</span>' +
                    '<span class="sort-text">' + shuffled[i].text + '</span>' +
                    '<div class="sort-arrows">' +
                        '<button class="sort-up" data-idx="' + i + '">▲</button>' +
                        '<button class="sort-down" data-idx="' + i + '">▼</button>' +
                    '</div>' +
                '</div>';
            }
            html += '</div>';
            html += '<button class="btn primary sort-submit" id="sort-submit">提交排序</button>';
            html += '</div>';
            this.container.innerHTML = html;

            var sortList = document.getElementById('sort-list');

            var moveItem = function(fromIdx, toIdx) {
                var items = sortList.querySelectorAll('.sort-item');
                if (toIdx < 0 || toIdx >= items.length) return;
                var fromEl = items[fromIdx];
                var toEl = items[toIdx];
                if (fromIdx < toIdx) {
                    sortList.insertBefore(fromEl, toEl.nextSibling);
                } else {
                    sortList.insertBefore(fromEl, toEl);
                }
                self.updateSortNumbers();
            };

            this.updateSortNumbers = function() {
                sortList.querySelectorAll('.sort-num').forEach(function(el, i) {
                    el.textContent = i + 1;
                });
                sortList.querySelectorAll('.sort-up, .sort-down').forEach(function(btn, i) {
                    btn.dataset.idx = i;
                });
            };

            sortList.addEventListener('click', function(e) {
                if (!self.gameActive) return;
                var btn = e.target.closest('.sort-up, .sort-down');
                if (!btn) return;
                var idx = parseInt(btn.dataset.idx);
                if (btn.classList.contains('sort-up')) {
                    moveItem(idx, idx - 1);
                } else {
                    moveItem(idx, idx + 1);
                }
            });

            var dragSrc = null;
            sortList.addEventListener('dragstart', function(e) {
                dragSrc = e.target.closest('.sort-item');
                if (dragSrc) { dragSrc.classList.add('dragging'); e.dataTransfer.effectAllowed = 'move'; }
            });
            sortList.addEventListener('dragend', function(e) {
                var el = e.target.closest('.sort-item');
                if (el) el.classList.remove('dragging');
                dragSrc = null;
            });
            sortList.addEventListener('dragover', function(e) { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; });
            sortList.addEventListener('drop', function(e) {
                e.preventDefault();
                var target = e.target.closest('.sort-item');
                if (!target || !dragSrc || target === dragSrc) return;
                var items = Array.from(sortList.querySelectorAll('.sort-item'));
                var fromIdx = items.indexOf(dragSrc);
                var toIdx = items.indexOf(target);
                moveItem(fromIdx, toIdx);
            });

            document.getElementById('sort-submit').addEventListener('click', function() {
                if (!self.gameActive) return;
                self.totalCount++;
                var items = sortList.querySelectorAll('.sort-item');
                var currentOrder = Array.from(items).map(function(el) { return parseInt(el.dataset.orig); });
                var correct = true;
                for (var i = 0; i < correctOrder.length; i++) {
                    if (currentOrder[i] !== correctOrder[i]) { correct = false; break; }
                }
                if (correct) {
                    self.correctCount++;
                    self.score += 300 + Math.max(0, (timeLimit - self.timeSpent) * 5);
                    self.updateScoreDisplay();
                    AudioFX.sfx.correct(AudioFX);
                    self.gameActive = false;
                    clearInterval(self.timerInterval);
                    self.submitResult();
                } else {
                    self.score = Math.max(0, self.score - 30);
                    self.updateScoreDisplay();
                    sortList.classList.add('error-shake');
                    setTimeout(function() { sortList.classList.remove('error-shake'); }, 500);
                }
            });

            this.startTimer(timeLimit,
                function(rem) { document.getElementById('game-timer-display').textContent = rem; },
                function() { self.gameActive = false; self.submitResult(); }
            );
        },

        /* ========== MATH SPEED ========== */
        initMathSpeed: function() {
            var self = this;
            var config = this.gameConfig;
            var problemCount = config.problem_count || 10;
            var timeLimit = config.time_limit || 60;
            var operators = config.operators || ['+', '-', '*'];
            var currentP = 0;
            var currentAnswer = 0;

            var html = this.renderGameHeader('🔢 数学速算', timeLimit);
            html += '<div class="game-body math-game">';
            html += '<div class="math-problem" id="math-problem"></div>';
            html += '<input type="number" id="math-input" class="math-input" placeholder="输入答案" autofocus>';
            html += '<div class="math-progress">第 <strong id="math-current">1</strong>/' + problemCount + ' 题</div>';
            html += '</div>';
            this.container.innerHTML = html;

            var generateProblem = function() {
                if (currentP >= problemCount) {
                    self.gameActive = false;
                    clearInterval(self.timerInterval);
                    self.submitResult();
                    return;
                }
                var op = operators[Math.floor(Math.random() * operators.length)];
                var a, b;
                if (op === '*') {
                    a = Math.floor(Math.random() * 20) + 2;
                    b = Math.floor(Math.random() * 12) + 2;
                } else if (op === '-') {
                    a = Math.floor(Math.random() * 100) + 10;
                    b = Math.floor(Math.random() * a);
                } else {
                    a = Math.floor(Math.random() * 100) + 1;
                    b = Math.floor(Math.random() * 100) + 1;
                }
                switch (op) {
                    case '+': currentAnswer = a + b; break;
                    case '-': currentAnswer = a - b; break;
                    case '*': currentAnswer = a * b; break;
                }
                document.getElementById('math-problem').textContent = a + ' ' + op + ' ' + b + ' = ?';
                document.getElementById('math-current').textContent = currentP + 1;
                document.getElementById('math-input').value = '';
                document.getElementById('math-input').focus();
            };

            document.getElementById('math-input').addEventListener('keydown', function(e) {
                if (e.key === 'Enter' && self.gameActive) {
                    self.totalCount++;
                    var answer = parseInt(this.value);
                    if (answer === currentAnswer) {
                        self.correctCount++;
                        self.score += 100;
                        self.updateScoreDisplay();
                        AudioFX.sfx.correct(AudioFX);
                        this.classList.add('correct-flash');
                    } else {
                        AudioFX.sfx.wrong(AudioFX);
                        this.classList.add('wrong-flash');
                    }
                    setTimeout(function() {
                        e.target.classList.remove('correct-flash', 'wrong-flash');
                    }, 300);
                    currentP++;
                    generateProblem();
                }
            });

            generateProblem();
            this.startTimer(timeLimit,
                function(rem) { document.getElementById('game-timer-display').textContent = rem; },
                function() { self.gameActive = false; self.submitResult(); }
            );
        },

        /* ========== CLICK REACTION ========== */
        initClickReaction: function() {
            var self = this;
            var config = this.gameConfig;
            var targetCount = config.target_count || 15;
            var timeLimit = config.time_limit || 20;
            var clicked = 0;
            var missed = 0;

            var html = this.renderGameHeader('🎯 反应点击', timeLimit);
            html += '<div class="game-body reaction-game" id="reaction-field">';
            html += '<div class="reaction-hint">点击出现的🎯目标！</div>';
            html += '<div class="reaction-stats">击中: <strong id="reaction-hit">0</strong>/' + targetCount + '</div>';
            html += '</div>';
            this.container.innerHTML = html;

            var field = document.getElementById('reaction-field');
            var spawnInterval = null;

            var spawnTarget = function() {
                if (!self.gameActive) return;
                var target = document.createElement('div');
                target.className = 'reaction-target';
                var maxX = field.clientWidth - 60;
                var maxY = field.clientHeight - 60;
                target.style.left = Math.max(10, Math.random() * maxX) + 'px';
                target.style.top = Math.max(10, Math.random() * maxY) + 'px';
                target.textContent = '🎯';

                var lifetime = 1500 + Math.random() * 1000;
                var timeoutId = setTimeout(function() {
                    if (target.parentNode) {
                        target.remove();
                        missed++;
                        self.totalCount++;
                    }
                }, lifetime);

                target.addEventListener('click', function(e) {
                    e.stopPropagation();
                    if (!self.gameActive) return;
                    clearTimeout(timeoutId);
                    target.remove();
                    clicked++;
                    self.totalCount++;
                    self.correctCount++;
                    self.score += 80;
                    self.updateScoreDisplay();
                    AudioFX.sfx.click(AudioFX);
                    document.getElementById('reaction-hit').textContent = clicked;
                    if (clicked >= targetCount) {
                        self.gameActive = false;
                        clearInterval(self.timerInterval);
                        clearInterval(spawnInterval);
                        self.submitResult();
                    }
                });

                field.appendChild(target);
                setTimeout(function() {
                    if (target.parentNode) {
                        target.classList.add('fading');
                    }
                }, lifetime - 300);
            };

            spawnInterval = setInterval(function() {
                if (!self.gameActive) { clearInterval(spawnInterval); return; }
                spawnTarget();
            }, 800);

            spawnTarget();

            this.startTimer(timeLimit,
                function(rem) { document.getElementById('game-timer-display').textContent = rem; },
                function() {
                    self.gameActive = false;
                    clearInterval(spawnInterval);
                    self.submitResult();
                }
            );
        },

        /* ========== DODGE GAME ========== */
        initDodgeGame: function() {
            var self = this;
            var config = this.gameConfig;
            var duration = config.duration || 30;
            var speed = config.speed || 1;
            var playerPos = 50;
            var obstacles = [];
            var dodged = 0;
            var hitCount = 0;
            var maxHits = 3;
            var frameId = null;
            var lastSpawn = 0;
            var spawnRate = 1200 / speed;
            var obstacleSpeed = 2 * speed;

            var html = this.renderGameHeader('🏃 躲避障碍', duration);
            html += '<div class="game-body dodge-game" id="dodge-field" tabindex="0">';
            html += '<div class="dodge-player" id="dodge-player">🦸</div>';
            html += '<div class="dodge-stats">';
            html += '<span>躲避: <strong id="dodge-count">0</strong></span>';
            html += '<span>生命: <strong id="dodge-lives">' + maxHits + '</strong></span>';
            html += '</div>';
            html += '<div class="dodge-controls">⬅ ➡ 方向键移动</div>';
            html += '</div>';
            this.container.innerHTML = html;

            var field = document.getElementById('dodge-field');
            var player = document.getElementById('dodge-player');
            var keys = {};
            field.focus();

            document.addEventListener('keydown', function(e) { keys[e.key] = true; });
            document.addEventListener('keyup', function(e) { keys[e.key] = false; });

            // 触屏方向键
            var touchControls = document.createElement('div');
            touchControls.className = 'dodge-touch-controls';
            touchControls.innerHTML =
                '<button class="dodge-touch-btn" id="dodge-touch-left">⬅</button>' +
                '<button class="dodge-touch-btn" id="dodge-touch-right">➡</button>';
            field.appendChild(touchControls);

            var touchLeft = document.getElementById('dodge-touch-left');
            var touchRight = document.getElementById('dodge-touch-right');
            var touchActive = { left: false, right: false };

            var addTouchListeners = function(btn, key) {
                btn.addEventListener('touchstart', function(e) {
                    e.preventDefault();
                    touchActive[key] = true;
                });
                btn.addEventListener('touchend', function(e) {
                    e.preventDefault();
                    touchActive[key] = false;
                });
                btn.addEventListener('mousedown', function(e) {
                    e.preventDefault();
                    touchActive[key] = true;
                });
                btn.addEventListener('mouseup', function(e) {
                    e.preventDefault();
                    touchActive[key] = false;
                });
                btn.addEventListener('mouseleave', function() {
                    touchActive[key] = false;
                });
            };
            addTouchListeners(touchLeft, 'left');
            addTouchListeners(touchRight, 'right');

            // 在 gameLoop 中处理触屏输入
            var origGameLoop = gameLoop;
            gameLoop = function() {
                if (touchActive.left) {
                    playerPos = Math.max(5, playerPos - 3);
                }
                if (touchActive.right) {
                    playerPos = Math.min(90, playerPos + 3);
                }
                origGameLoop();
            };

            var spawnObstacle = function() {
                var obs = document.createElement('div');
                obs.className = 'dodge-obstacle';
                obs.textContent = ['💣', '⚡', '🔥', '💀'][Math.floor(Math.random() * 4)];
                obs.style.left = Math.max(5, Math.random() * 85) + '%';
                obs.style.top = '-50px';
                obs.dataset.y = -50;
                field.appendChild(obs);
                obstacles.push(obs);
            };

            var gameLoop = function() {
                if (!self.gameActive) {
                    if (frameId) cancelAnimationFrame(frameId);
                    return;
                }

                if (keys['ArrowLeft'] || keys['a'] || keys['A']) {
                    playerPos = Math.max(5, playerPos - 3);
                }
                if (keys['ArrowRight'] || keys['d'] || keys['D']) {
                    playerPos = Math.min(90, playerPos + 3);
                }
                player.style.left = playerPos + '%';

                var now = Date.now();
                if (now - lastSpawn > spawnRate) {
                    lastSpawn = now;
                    spawnObstacle();
                }

                var playerRect = player.getBoundingClientRect();
                var toRemove = [];

                for (var i = 0; i < obstacles.length; i++) {
                    var obs = obstacles[i];
                    var y = parseFloat(obs.dataset.y) + obstacleSpeed;
                    obs.dataset.y = y;
                    obs.style.top = y + 'px';

                    var obsRect = obs.getBoundingClientRect();
                    if (obsRect.bottom > playerRect.top &&
                        obsRect.top < playerRect.bottom &&
                        obsRect.right > playerRect.left + 10 &&
                        obsRect.left < playerRect.right - 10) {
                        hitCount++;
                        self.totalCount++;
                        AudioFX.sfx.hit(AudioFX);
                        document.getElementById('dodge-lives').textContent = maxHits - hitCount;
                        obs.classList.add('dodge-hit');
                        toRemove.push(obs);
                        player.classList.add('hit-flash');
                        setTimeout(function() { player.classList.remove('hit-flash'); }, 300);

                        if (hitCount >= maxHits) {
                            self.gameActive = false;
                            clearInterval(self.timerInterval);
                            if (frameId) cancelAnimationFrame(frameId);
                            self.submitResult();
                            return;
                        }
                    } else if (y > field.clientHeight + 50) {
                        dodged++;
                        self.totalCount++;
                        self.correctCount++;
                        self.score += 50;
                        self.updateScoreDisplay();
                        AudioFX.sfx.dodge(AudioFX);
                        document.getElementById('dodge-count').textContent = dodged;
                        toRemove.push(obs);
                    }
                }

                for (var j = 0; j < toRemove.length; j++) {
                    var idx = obstacles.indexOf(toRemove[j]);
                    if (idx >= 0) obstacles.splice(idx, 1);
                    if (toRemove[j].parentNode) toRemove[j].remove();
                }

                frameId = requestAnimationFrame(gameLoop);
            };

            lastSpawn = Date.now();
            spawnObstacle();
            gameLoop();

            this.startTimer(duration,
                function(rem) { document.getElementById('game-timer-display').textContent = rem; },
                function() {
                    self.gameActive = false;
                    if (frameId) cancelAnimationFrame(frameId);
                    self.submitResult();
                }
            );
        },

        /* ========== UTILS ========== */
        shuffleArray: function(arr) {
            var a = arr.slice();
            for (var i = a.length - 1; i > 0; i--) {
                var j = Math.floor(Math.random() * (i + 1));
                var tmp = a[i]; a[i] = a[j]; a[j] = tmp;
            }
            return a;
        },

        escapeHtml: function(text) {
            var div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }
    };

    window.DungeonGameEngine = GameEngine;
})();
