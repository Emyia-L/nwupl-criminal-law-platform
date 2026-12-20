import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { ConfigProvider } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import App from './App';
import { IdentityProvider } from './identity';
import './styles.css';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ConfigProvider
      locale={zhCN}
      theme={{
        token: {
          colorPrimary: '#9e271e',
          colorInfo: '#9e271e',
          colorSuccess: '#355e3b',
          colorWarning: '#9c6b21',
          colorError: '#a82218',
          colorText: '#211812',
          colorTextSecondary: '#584532',
          colorTextTertiary: '#7d6850',
          colorBgLayout: '#f3ead6',
          colorBgContainer: '#fbf5e6',
          colorBgElevated: '#fdf8ec',
          colorBorder: '#c6af88',
          colorBorderSecondary: '#dfd0b4',
          borderRadius: 3,
          borderRadiusLG: 4,
          borderRadiusSM: 2,
          fontFamily:
            '"Noto Serif SC", "Songti SC", "STSong", "STKaiti", "KaiTi", "Microsoft YaHei", serif',
          fontSize: 14,
          controlHeight: 36,
        },
        components: {
          Card: {
            borderRadiusLG: 4,
            headerBg: 'rgba(236, 222, 193, 0.45)',
            headerFontSize: 17,
            paddingLG: 20,
          },
          Button: {
            borderRadius: 2,
            fontWeight: 600,
            primaryShadow: '0 3px 10px rgba(140, 30, 22, 0.24)',
          },
          Input: {
            borderRadius: 2,
            colorBgContainer: '#fffdf7',
            activeShadow: '0 0 0 2px rgba(158, 39, 30, 0.14)',
          },
          Select: {
            borderRadius: 2,
            colorBgContainer: '#fffdf7',
          },
          Tabs: {
            inkBarColor: '#9e271e',
            itemActiveColor: '#9e271e',
            itemSelectedColor: '#9e271e',
            itemHoverColor: '#781a13',
            titleFontSize: 15.5,
          },
          Tag: {
            borderRadiusSM: 2,
          },
        },
      }}
    >
      <BrowserRouter>
        <IdentityProvider>
          <App />
        </IdentityProvider>
      </BrowserRouter>
    </ConfigProvider>
  </React.StrictMode>,
);
