import { useEffect, useState, type FormEvent } from 'react';
import { Input, Modal, Radio } from 'antd';
import { hubRequest } from '../api/classroom';
import { useIdentity, type AuthModalTab } from '../identity';
import CoiledXiezhiSvg from './CoiledXiezhiSvg';
import './auth-modal.css';

interface ProfileInfo {
  id: string;
  display_name: string;
  role: string;
  username: string;
  phone: string | null;
  email: string | null;
}

interface SendCodeResult {
  ok: boolean;
  target: string;
  channel: 'phone' | 'email';
  expires_in: number;
  delivery: string;
  demo_code?: string;
  message: string;
}

export default function AuthModal() {
  const {
    identity,
    authModalOpen,
    authModalTab,
    authPromptHint,
    closeAuthModal,
    completeAuthSuccess,
    logout,
  } = useIdentity();

  const [tab, setTab] = useState<AuthModalTab>(authModalTab);
  const [role, setRole] = useState<'student' | 'teacher'>('student');

  // Shared fields
  const [target, setTarget] = useState('');
  const [password, setPassword] = useState('');
  const [otpCode, setOtpCode] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [regOtpChannel, setRegOtpChannel] = useState<'phone' | 'email'>('phone');
  const [inviteCode, setInviteCode] = useState('');

  // Status & countdown
  const [busy, setBusy] = useState(false);
  const [sendingCode, setSendingCode] = useState(false);
  const [countdown, setCountdown] = useState(0);
  const [notice, setNotice] = useState('');
  const [errorMsg, setErrorMsg] = useState('');
  const [sandboxCode, setSandboxCode] = useState('');

  // Logged-in profile state
  const [profile, setProfile] = useState<ProfileInfo | null>(null);

  useEffect(() => {
    if (authModalOpen) {
      setTab(authModalTab);
      setErrorMsg('');
      setNotice('');
      setSandboxCode('');
      setOtpCode('');
      setPassword('');
    }
  }, [authModalOpen, authModalTab]);

  useEffect(() => {
    if (countdown <= 0) return;
    const timer = window.setInterval(() => {
      setCountdown((c) => (c > 0 ? c - 1 : 0));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [countdown]);

  useEffect(() => {
    if (!authModalOpen || !identity || tab !== 'security') return;
    let active = true;
    hubRequest<ProfileInfo>('/account/profile')
      .then((p) => {
        if (!active) return;
        setProfile(p);
        setPhone(p.phone || '');
        setEmail(p.email || '');
        setTarget(p.phone || p.email || '');
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [authModalOpen, identity, tab]);

  function switchTab(next: AuthModalTab) {
    setTab(next);
    setErrorMsg('');
    setNotice('');
    setSandboxCode('');
    setOtpCode('');
    setPassword('');
  }

  async function requestOtp(purpose: 'login' | 'register' | 'reset_password' | 'bind', explicitTarget?: string) {
    const rawTarget = (explicitTarget ?? target).trim();
    if (!rawTarget) {
      setErrorMsg('请先填写接收验证码的手机号码或电子邮箱。');
      return;
    }
    setSendingCode(true);
    setErrorMsg('');
    setNotice('');
    try {
      const res = await hubRequest<SendCodeResult>('/account/send-code', {
        method: 'POST',
        body: { target: rawTarget, purpose },
      });
      setCountdown(60);
      setNotice(res.message);
      if (res.demo_code) {
        setSandboxCode(res.demo_code);
      }
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : '验证码发送失败，请重试。');
    } finally {
      setSendingCode(false);
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrorMsg('');
    try {
      if (tab === 'code_login') {
        await hubRequest('/account/login-code', {
          method: 'POST',
          body: { target: target.trim(), code: otpCode.trim() },
        });
        await completeAuthSuccess();
      } else if (tab === 'pwd_login') {
        await hubRequest('/account/login', {
          method: 'POST',
          body: { username: target.trim(), password },
        });
        await completeAuthSuccess();
      } else if (tab === 'register') {
        const otpTarget = regOtpChannel === 'phone' ? phone.trim() : email.trim();
        await hubRequest('/account/register', {
          method: 'POST',
          body: {
            display_name: displayName.trim(),
            phone: phone.trim(),
            email: email.trim(),
            otp_target: otpTarget,
            otp_code: otpCode.trim(),
            password,
            role,
            invite_code: role === 'teacher' ? inviteCode.trim() : '',
            auto_login: true,
          },
        });
        await completeAuthSuccess();
      } else if (tab === 'reset_pwd') {
        await hubRequest('/account/change-password-code', {
          method: 'POST',
          body: {
            target: target.trim(),
            code: otpCode.trim(),
            new_password: password,
          },
        });
        setSandboxCode('');
        setOtpCode('');
        setPassword('');
        if (identity) {
          await logout();
        } else {
          setTab('pwd_login');
          setNotice('密码已通过验证码核验重设成功，请使用新密码登录。');
        }
      } else if (tab === 'security') {
        const bindTarget = regOtpChannel === 'phone' ? phone.trim() : email.trim();
        const res = await hubRequest<{ phone: string | null; email: string | null }>('/account/bind-contact', {
          method: 'POST',
          body: {
            phone: phone.trim(),
            email: email.trim(),
            target: bindTarget,
            code: otpCode.trim(),
          },
        });
        setProfile((prev) => (prev ? { ...prev, phone: res.phone, email: res.email } : prev));
        setNotice('手机与邮箱绑定信息已更新。');
        setOtpCode('');
        setSandboxCode('');
      }
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : '操作失败，请核对信息后重试。');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={authModalOpen}
      onCancel={closeAuthModal}
      footer={null}
      width={520}
      centered
      className="codex-auth-modal"
      destroyOnHidden={false}
    >
      <div className="codex-auth-container">
        <header className="codex-auth-head">
          <CoiledXiezhiSvg size={46} />
          <div>
            <div className="codex-auth-title">
              西北政法大学 · 刑法智析
              <span className="codex-seal-badge">名册核验</span>
            </div>
            <p className="codex-auth-sub">
              {authPromptHint || '学生与教师均支持手机号、电子邮箱接收验证码便捷登录与安全改密'}
            </p>
          </div>
        </header>

        {/* Navigation Bamboo Slips */}
        {identity && tab === 'security' ? (
          <div className="codex-auth-tabs">
            <button type="button" className="active" onClick={() => switchTab('security')}>
              绑定手机与邮箱
            </button>
            <button
              type="button"
              onClick={() => {
                switchTab('reset_pwd');
                if (profile?.phone || profile?.email) {
                  setTarget(profile.phone || profile.email || '');
                }
              }}
            >
              验证码修改密码
            </button>
          </div>
        ) : (
          <div className="codex-auth-tabs">
            <button
              type="button"
              className={tab === 'code_login' ? 'active' : ''}
              onClick={() => switchTab('code_login')}
            >
              验证码登录
            </button>
            <button
              type="button"
              className={tab === 'pwd_login' ? 'active' : ''}
              onClick={() => switchTab('pwd_login')}
            >
              密码登录
            </button>
            <button
              type="button"
              className={tab === 'register' ? 'active' : ''}
              onClick={() => switchTab('register')}
            >
              注册账号
            </button>
            <button
              type="button"
              className={tab === 'reset_pwd' ? 'active' : ''}
              onClick={() => switchTab('reset_pwd')}
            >
              修改密码
            </button>
          </div>
        )}

        <form className="codex-auth-form" onSubmit={handleSubmit}>
          {/* TAB 1: OTP CODE LOGIN */}
          {tab === 'code_login' && (
            <>
              <label className="codex-field-label">已绑定手机号或电子邮箱（学生 / 教师通用）</label>
              <Input
                size="large"
                placeholder="请输入 11 位手机号或电子邮箱"
                value={target}
                required
                onChange={(e) => setTarget(e.target.value)}
              />
              <label className="codex-field-label">6 位动态验证码</label>
              <div className="codex-otp-row">
                <Input
                  size="large"
                  placeholder="请输入 6 位验证码"
                  maxLength={8}
                  value={otpCode}
                  required
                  onChange={(e) => setOtpCode(e.target.value)}
                />
                <button
                  type="button"
                  className="codex-otp-btn"
                  disabled={sendingCode || countdown > 0}
                  onClick={() => void requestOtp('login')}
                >
                  {countdown > 0 ? `${countdown}s 后重发` : sendingCode ? '发送中…' : '获取验证码'}
                </button>
              </div>
            </>
          )}

          {/* TAB 2: PASSWORD LOGIN */}
          {tab === 'pwd_login' && (
            <>
              <label className="codex-field-label">手机号 / 电子邮箱 / 原账号名</label>
              <Input
                size="large"
                placeholder="请输入手机号、邮箱或原注册账号"
                value={target}
                required
                autoComplete="username"
                onChange={(e) => setTarget(e.target.value)}
              />
              <label className="codex-field-label">登录密码</label>
              <Input.Password
                size="large"
                placeholder="请输入登录密码（至少 8 位）"
                value={password}
                required
                minLength={8}
                autoComplete="current-password"
                onChange={(e) => setPassword(e.target.value)}
              />
            </>
          )}

          {/* TAB 3: DUAL PHONE + EMAIL REGISTRATION */}
          {tab === 'register' && (
            <>
              <div className="codex-role-picker">
                <Radio.Group
                  optionType="button"
                  buttonStyle="solid"
                  value={role}
                  onChange={(e) => setRole(e.target.value)}
                  options={[
                    { label: '学生身份注册', value: 'student' },
                    { label: '教师身份注册', value: 'teacher' },
                  ]}
                />
              </div>

              <div className="codex-two-col">
                <div>
                  <label className="codex-field-label">真实姓名 / 称谓</label>
                  <Input
                    placeholder="如：张明 / 李老师"
                    value={displayName}
                    required
                    maxLength={60}
                    onChange={(e) => setDisplayName(e.target.value)}
                  />
                </div>
                {role === 'teacher' && (
                  <div>
                    <label className="codex-field-label">教师授权邀请码</label>
                    <Input.Password
                      placeholder="请输入教师邀请码"
                      value={inviteCode}
                      required
                      onChange={(e) => setInviteCode(e.target.value)}
                    />
                  </div>
                )}
              </div>

              <div className="codex-two-col">
                <div>
                  <label className="codex-field-label">绑定手机号码（必填）</label>
                  <Input
                    placeholder="11 位手机号码"
                    value={phone}
                    required
                    maxLength={11}
                    onChange={(e) => setPhone(e.target.value)}
                  />
                </div>
                <div>
                  <label className="codex-field-label">绑定电子邮箱（必填）</label>
                  <Input
                    placeholder="example@nwupl.edu.cn"
                    value={email}
                    required
                    maxLength={120}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
              </div>

              <label className="codex-field-label">
                接收注册验证码渠道：
                <span className="codex-inline-radios">
                  <label>
                    <input
                      type="radio"
                      checked={regOtpChannel === 'phone'}
                      onChange={() => setRegOtpChannel('phone')}
                    />{' '}
                    手机短信验证
                  </label>
                  <label>
                    <input
                      type="radio"
                      checked={regOtpChannel === 'email'}
                      onChange={() => setRegOtpChannel('email')}
                    />{' '}
                    电子邮箱验证
                  </label>
                </span>
              </label>

              <div className="codex-otp-row">
                <Input
                  placeholder="请输入 6 位注册验证码"
                  value={otpCode}
                  required
                  maxLength={8}
                  onChange={(e) => setOtpCode(e.target.value)}
                />
                <button
                  type="button"
                  className="codex-otp-btn"
                  disabled={sendingCode || countdown > 0}
                  onClick={() =>
                    void requestOtp('register', regOtpChannel === 'phone' ? phone.trim() : email.trim())
                  }
                >
                  {countdown > 0 ? `${countdown}s` : '获取验证码'}
                </button>
              </div>

              <label className="codex-field-label">设置登录密码（至少 8 位）</label>
              <Input.Password
                placeholder="请设置安全密码（至少 8 位）"
                value={password}
                required
                minLength={8}
                autoComplete="new-password"
                onChange={(e) => setPassword(e.target.value)}
              />
            </>
          )}

          {/* TAB 4: OTP CHANGE / RESET PASSWORD */}
          {tab === 'reset_pwd' && (
            <>
              <label className="codex-field-label">已绑定手机号或电子邮箱</label>
              <Input
                size="large"
                placeholder="请输入账号绑定的手机号或电子邮箱"
                value={target}
                required
                onChange={(e) => setTarget(e.target.value)}
              />
              <label className="codex-field-label">身份核验验证码</label>
              <div className="codex-otp-row">
                <Input
                  size="large"
                  placeholder="请输入 6 位验证码"
                  value={otpCode}
                  required
                  maxLength={8}
                  onChange={(e) => setOtpCode(e.target.value)}
                />
                <button
                  type="button"
                  className="codex-otp-btn"
                  disabled={sendingCode || countdown > 0}
                  onClick={() => void requestOtp('reset_password')}
                >
                  {countdown > 0 ? `${countdown}s` : '获取验证码'}
                </button>
              </div>
              <label className="codex-field-label">设置新密码（至少 8 位）</label>
              <Input.Password
                size="large"
                placeholder="请输入新登录密码（至少 8 位）"
                value={password}
                required
                minLength={8}
                autoComplete="new-password"
                onChange={(e) => setPassword(e.target.value)}
              />
            </>
          )}

          {/* TAB 5: LOGGED-IN SECURITY & CONTACT BINDING */}
          {tab === 'security' && identity && (
            <>
              <div className="codex-profile-box">
                <div>
                  <strong>{identity.display_name}</strong>（{identity.role === 'teacher' ? '教师' : '学生'}）
                </div>
                <small>
                  当前绑定手机：{profile?.phone || '尚未绑定'} ｜ 当前绑定邮箱：{profile?.email || '尚未绑定'}
                </small>
              </div>

              <div className="codex-two-col">
                <div>
                  <label className="codex-field-label">绑定 / 更新手机号</label>
                  <Input
                    placeholder="11 位手机号"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                  />
                </div>
                <div>
                  <label className="codex-field-label">绑定 / 更新电子邮箱</label>
                  <Input
                    placeholder="电子邮箱地址"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
              </div>

              <label className="codex-field-label">
                选择验证渠道：
                <span className="codex-inline-radios">
                  <label>
                    <input
                      type="radio"
                      checked={regOtpChannel === 'phone'}
                      onChange={() => setRegOtpChannel('phone')}
                    />{' '}
                    验证手机号
                  </label>
                  <label>
                    <input
                      type="radio"
                      checked={regOtpChannel === 'email'}
                      onChange={() => setRegOtpChannel('email')}
                    />{' '}
                    验证邮箱
                  </label>
                </span>
              </label>

              <div className="codex-otp-row">
                <Input
                  placeholder="请输入 6 位验证码确认绑定"
                  value={otpCode}
                  required
                  onChange={(e) => setOtpCode(e.target.value)}
                />
                <button
                  type="button"
                  className="codex-otp-btn"
                  disabled={sendingCode || countdown > 0}
                  onClick={() =>
                    void requestOtp('bind', regOtpChannel === 'phone' ? phone.trim() : email.trim())
                  }
                >
                  {countdown > 0 ? `${countdown}s` : '获取验证码'}
                </button>
              </div>
            </>
          )}

          {sandboxCode && (
            <div className="codex-sandbox-banner">
              <span>丹朱信笺 · 验证码直显：</span>
              <strong>{sandboxCode}</strong>
              <button
                type="button"
                className="codex-fill-code-btn"
                onClick={() => setOtpCode(sandboxCode)}
              >
                一键填入
              </button>
            </div>
          )}

          {notice && !sandboxCode && <div className="codex-auth-notice">{notice}</div>}
          {errorMsg && (
            <div className="codex-auth-error" role="alert">
              {errorMsg}
            </div>
          )}

          <button type="submit" className="codex-submit-btn" disabled={busy}>
            {busy
              ? '正在核验名册…'
              : tab === 'code_login'
                ? '验印登录'
                : tab === 'pwd_login'
                  ? '密码登录'
                  : tab === 'register'
                    ? '绑定手机邮箱并注册入馆'
                    : tab === 'reset_pwd'
                      ? '核验验证码并重设密码'
                      : '保存手机与邮箱绑定'}
          </button>
        </form>
      </div>
    </Modal>
  );
}
