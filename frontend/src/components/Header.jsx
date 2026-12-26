import React, { useEffect } from 'react';
import {
  ShieldCheck,
  Settings,
  FileDown,
  PanelLeftClose,
  PanelLeftOpen,
  Menu,
  X,
  FileSpreadsheet,
} from 'lucide-react';
import { getReportDownloadUrl } from '../api';
import { NAV_GROUPS, ALL_NAV_ITEMS } from '../navConfig';

export function Sidebar({
  activeTab,
  setActiveTab,
  backendOnline,
  collapsed,
  setCollapsed,
  mobileOpen,
  setMobileOpen,
  onOpenSettings,
}) {
  useEffect(() => {
    if (!mobileOpen) return;
    const onKeyDown = (e) => {
      if (e.key === 'Escape') setMobileOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mobileOpen, setMobileOpen]);

  const handleSelect = (id) => {
    setActiveTab(id);
    setMobileOpen(false);
  };

  return (
    <>
      <div
        className={`sidebar-overlay ${mobileOpen ? 'open' : ''}`}
        onClick={() => setMobileOpen(false)}
        aria-hidden="true"
      />
      <aside
        className={`sidebar ${collapsed ? 'collapsed' : ''} ${mobileOpen ? 'mobile-open' : ''}`}
        aria-label="Primary Sidebar Navigation"
      >
        <div className="sidebar-header">
          <div className="brand-section">
            <div className="brand-icon-wrapper" aria-hidden="true">
              <ShieldCheck size={20} color="#ffffff" />
            </div>
            {(!collapsed || mobileOpen) && (
              <div className="brand-text">
                <div className="brand-title">RIDERGUARD</div>
                <div className="brand-subtitle">Safety Telemetry Platform</div>
              </div>
            )}
          </div>

          <button
            type="button"
            className="sidebar-toggle-btn desktop-collapse-btn"
            onClick={() => setCollapsed(c => !c)}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
          </button>

          {mobileOpen && (
            <button
              type="button"
              className="sidebar-toggle-btn"
              onClick={() => setMobileOpen(false)}
              aria-label="Close navigation menu"
            >
              <X size={17} />
            </button>
          )}
        </div>

        <nav className="sidebar-nav" aria-label="Main Navigation">
          {NAV_GROUPS.map((group) => (
            <div className="nav-group" key={group.label}>
              <div className="nav-group-label">{group.label}</div>
              {group.items.map((item) => {
                const Icon = item.icon;
                const isActive = activeTab === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    id={item.domId}
                    className={`nav-item-btn ${isActive ? 'active' : ''}`}
                    onClick={() => handleSelect(item.id)}
                    aria-current={isActive ? 'page' : undefined}
                    title={collapsed && !mobileOpen ? item.label : undefined}
                  >
                    <Icon size={17} />
                    <span className="nav-item-label">{item.label}</span>
                  </button>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-status-row" title={backendOnline ? 'Backend API Connected' : 'Connecting to Backend API'}>
            <span className={`status-dot ${backendOnline ? 'online' : 'offline'}`} />
            <span className="sidebar-status-text">
              {backendOnline ? 'API Connected' : 'API Offline / Connecting'}
            </span>
          </div>

          <button
            type="button"
            className="nav-item-btn"
            onClick={() => {
              setMobileOpen(false);
              onOpenSettings();
            }}
            title="Settings"
          >
            <Settings size={17} />
            <span className="nav-item-label">Settings</span>
          </button>
        </div>
      </aside>
    </>
  );
}

export default function Header({
  activeTab,
  backendOnline,
  currentAnalysis,
  onOpenSettings,
  onOpenMobileMenu,
}) {
  const activeMeta = ALL_NAV_ITEMS.find(i => i.id === activeTab) || ALL_NAV_ITEMS[0];

  return (
    <header className="topbar">
      <div className="topbar-left">
        <button
          type="button"
          className="mobile-menu-btn"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
        >
          <Menu size={18} />
        </button>

        <div style={{ minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.55rem' }}>
            <h1 className="topbar-page-title">{activeMeta.label}</h1>
            <span className="badge-research">Research Prototype</span>
          </div>
          <div className="topbar-breadcrumb">
            RiderGuard / {activeMeta.group} / {activeMeta.label}
          </div>
        </div>
      </div>

      <div className="topbar-actions">
        {currentAnalysis && (
          <span className="active-file-pill" title={currentAnalysis.filename}>
            <FileSpreadsheet size={13} color="var(--accent-cyan)" style={{ flexShrink: 0 }} />
            <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{currentAnalysis.filename}</span>
          </span>
        )}

        <span
          className={`badge ${backendOnline ? 'badge-low' : 'badge-critical'}`}
          style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem', padding: '0.24rem 0.55rem' }}
          title={backendOnline ? 'API Live' : 'API Offline'}
        >
          <span className={`status-dot ${backendOnline ? 'online' : 'offline'}`} style={{ width: '6px', height: '6px' }} />
          <span className="hide-mobile-label">{backendOnline ? 'API Live' : 'Offline'}</span>
        </span>

        {currentAnalysis && (
          <a
            href={getReportDownloadUrl(currentAnalysis.id)}
            target="_blank"
            rel="noreferrer"
            className="btn btn-secondary btn-sm"
            title="Download Publication Quality PDF Report"
            aria-label="Export PDF Report"
            id="btn-export-pdf"
          >
            <FileDown size={15} />
            <span className="hide-mobile-label">Export PDF</span>
          </a>
        )}

        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={onOpenSettings}
          title="Configure Algorithm Parameters & Weights"
          aria-label="Open Settings"
          id="btn-open-settings"
        >
          <Settings size={17} />
        </button>
      </div>
    </header>
  );
}
