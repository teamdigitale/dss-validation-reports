/**
 * DSS - Digital Signature Services
 * Copyright (C) 2015 European Commission, provided under the CEF programme
 * <p>
 * This file is part of the "DSS - Digital Signature Services" project.
 * <p>
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Lesser General Public
 * License as published by the Free Software Foundation; either
 * version 2.1 of the License, or (at your option) any later version.
 * <p>
 * This library is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
 * Lesser General Public License for more details.
 * <p>
 * You should have received a copy of the GNU Lesser General Public
 * License along with this library; if not, write to the Free Software
 * Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301  USA
 */
package eu.europa.esig.dss.ws.validation.server;

import eu.europa.esig.dss.detailedreport.DetailedReportFacade;
import eu.europa.esig.dss.detailedreport.jaxb.XmlDetailedReport;
import eu.europa.esig.dss.simplereport.SimpleReportFacade;
import eu.europa.esig.dss.simplereport.jaxb.XmlSimpleReport;
import org.apache.fop.apps.FOUserAgent;
import org.apache.fop.apps.Fop;
import org.apache.fop.apps.FopFactory;
import org.apache.fop.apps.FopFactoryBuilder;
import org.apache.fop.apps.MimeConstants;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import javax.xml.transform.Result;
import javax.xml.transform.sax.SAXResult;
import java.io.ByteArrayOutputStream;
import java.io.File;

/**
 * Service for generating SimpleReport and DetailedReport in PDF format.
 */
public class ReportPdfService {

	private static final Logger LOG = LoggerFactory.getLogger(ReportPdfService.class);

	private static volatile FopFactory fopFactory;
	private static volatile FOUserAgent foUserAgent;

	private static FopFactory getFopFactory() {
		if (fopFactory == null) {
			synchronized (ReportPdfService.class) {
				if (fopFactory == null) {
					try {
						FopFactoryBuilder builder = new FopFactoryBuilder(new File(".").toURI());
						builder.setAccessibility(true);
						fopFactory = builder.build();
						foUserAgent = fopFactory.newFOUserAgent();
						foUserAgent.setCreator("DSS Validation Server");
						foUserAgent.setAccessibility(true);
					} catch (Exception e) {
						throw new RuntimeException("Failed to initialize FOP factory", e);
					}
				}
			}
		}
		return fopFactory;
	}

	private static FOUserAgent getFoUserAgent() {
		if (foUserAgent == null) {
			getFopFactory();
		}
		return foUserAgent;
	}

	/**
	 * Generates a PDF from the SimpleReport.
	 *
	 * @param simpleReport {@link XmlSimpleReport}
	 * @return PDF bytes
	 */
	public byte[] generateSimpleReportPdf(XmlSimpleReport simpleReport) {
		if (simpleReport == null) {
			throw new IllegalArgumentException("SimpleReport cannot be null");
		}
		try (ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
			Fop fop = getFopFactory().newFop(MimeConstants.MIME_PDF, getFoUserAgent(), baos);
			Result result = new SAXResult(fop.getDefaultHandler());
			SimpleReportFacade.newFacade().generatePdfReport(simpleReport, result);
			return baos.toByteArray();
		} catch (Exception e) {
			LOG.error("Failed to generate SimpleReport PDF", e);
			throw new RuntimeException("Failed to generate SimpleReport PDF: " + e.getMessage(), e);
		}
	}

	/**
	 * Generates a PDF from the DetailedReport.
	 *
	 * @param detailedReport {@link XmlDetailedReport}
	 * @return PDF bytes
	 */
	public byte[] generateDetailedReportPdf(XmlDetailedReport detailedReport) {
		if (detailedReport == null) {
			throw new IllegalArgumentException("DetailedReport cannot be null");
		}
		try (ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
			Fop fop = getFopFactory().newFop(MimeConstants.MIME_PDF, getFoUserAgent(), baos);
			Result result = new SAXResult(fop.getDefaultHandler());
			DetailedReportFacade.newFacade().generatePdfReport(detailedReport, result);
			return baos.toByteArray();
		} catch (Exception e) {
			LOG.error("Failed to generate DetailedReport PDF", e);
			throw new RuntimeException("Failed to generate DetailedReport PDF: " + e.getMessage(), e);
		}
	}
}
