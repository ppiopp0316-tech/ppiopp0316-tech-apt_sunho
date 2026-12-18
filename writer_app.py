import streamlit as st

from writer_submit import render_writer_submission


def main():
    st.set_page_config(
        page_title='애드플래닝 작가 제출·자동검수',
        page_icon='✍️',
        layout='centered',
        initial_sidebar_state='collapsed',
    )
    render_writer_submission()


if __name__ == '__main__':
    main()
